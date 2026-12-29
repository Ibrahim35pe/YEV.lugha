#![allow(clippy::type_complexity)]

mod assembler;
mod ast;
mod checker;
mod codegen;
mod codegen_aarch64;
mod contract_prove;
mod debugger;
mod diag;
mod fmt;
mod lexer;
mod lsp;
mod mobile_tools;
mod native_debug;
mod opt;
mod parser;
mod tools;
mod ucd;
mod yir;

use std::process::ExitCode;

const VERSION: &str = env!("CARGO_PKG_VERSION");

/// Span lines of items from imported file `i` are offset by
/// `i * LINE_OFFSET` so checker diagnostics (which carry only
/// line/col) can be attributed to the file they came from. The root
/// file is index 0 (no offset). Consumers that print lines decode
/// with [`decode_line`]; the offset is kept in the program so the
/// checker's (line, col)-keyed side tables still match during YIR
/// lowering.
const LINE_OFFSET: usize = 1_000_000;

fn decode_line(line: usize) -> (usize, usize) {
    (line / LINE_OFFSET, line % LINE_OFFSET)
}

/// A diagnostic together with the file it belongs to.
#[derive(Debug)]
struct FileDiag {
    file: String,
    diag: diag::Diagnostic,
}

impl FileDiag {
    fn new(file: &str, diag: diag::Diagnostic) -> Self {
        Self {
            file: file.to_string(),
            diag,
        }
    }
    fn render(&self) -> String {
        self.diag.render(&self.file)
    }
}

struct Frontend {
    prog: ast::Program,
    checker: checker::Checker,
    /// Display paths by file index (see LINE_OFFSET); [0] is the root.
    files: Vec<String>,
    /// Packages resolved while loading (direct and transitive).
    packages: Vec<tools::ResolvedPackage>,
}

impl Frontend {
    fn file_for_line(&self, line: usize) -> (String, usize) {
        let (idx, real) = decode_line(line);
        let file = self
            .files
            .get(idx)
            .cloned()
            .unwrap_or_else(|| self.files.first().cloned().unwrap_or_default());
        (file, real)
    }
}

// ---- span line offsetting (import attribution) ----

fn offset_span(span: &mut diag::Span, delta: i64) {
    span.line = (span.line as i64 + delta).max(1) as usize;
}

fn offset_type(t: &mut ast::TypeExpr, delta: i64) {
    match t {
        ast::TypeExpr::Named(_, span)
        | ast::TypeExpr::Option(_, span)
        | ast::TypeExpr::Result(_, _, span)
        | ast::TypeExpr::List(_, span)
        | ast::TypeExpr::Tuple(_, span)
        | ast::TypeExpr::Generic(_, _, span)
        | ast::TypeExpr::Fn(_, _, span)
        | ast::TypeExpr::Ref(_, _, span) => offset_span(span, delta),
    }
    match t {
        ast::TypeExpr::Option(inner, _) | ast::TypeExpr::List(inner, _) => {
            offset_type(inner, delta)
        }
        ast::TypeExpr::Result(a, b, _) => {
            offset_type(a, delta);
            offset_type(b, delta);
        }
        ast::TypeExpr::Tuple(ts, _) | ast::TypeExpr::Generic(_, ts, _) => {
            for t in ts {
                offset_type(t, delta);
            }
        }
        ast::TypeExpr::Fn(params, ret, _) => {
            for p in params {
                offset_type(p, delta);
            }
            offset_type(ret, delta);
        }
        ast::TypeExpr::Ref(_, inner, _) => offset_type(inner, delta),
        ast::TypeExpr::Named(_, _) => {}
    }
}

fn offset_fn(f: &mut ast::FnDecl, delta: i64) {
    offset_span(&mut f.span, delta);
    for (_, t, span) in &mut f.params {
        offset_type(t, delta);
        offset_span(span, delta);
    }
    offset_type(&mut f.ret, delta);
    offset_block(&mut f.body, delta);
}

fn offset_item(item: &mut ast::Item, delta: i64) {
    if delta == 0 {
        return;
    }
    match item {
        ast::Item::Import(_, span, _, _) => offset_span(span, delta),
        ast::Item::Fn(f) => offset_fn(f, delta),
        ast::Item::Struct(s) => {
            offset_span(&mut s.span, delta);
            for (_, t, span) in &mut s.fields {
                offset_type(t, delta);
                offset_span(span, delta);
            }
        }
        ast::Item::Enum(e) => {
            offset_span(&mut e.span, delta);
            for (_, payload, span) in &mut e.variants {
                for t in payload {
                    offset_type(t, delta);
                }
                offset_span(span, delta);
            }
        }
        ast::Item::Const(c) => {
            offset_span(&mut c.span, delta);
            offset_type(&mut c.ty, delta);
            offset_expr(&mut c.value, delta);
        }
        ast::Item::Impl(im) => {
            offset_span(&mut im.span, delta);
            for m in &mut im.methods {
                offset_fn(m, delta);
            }
        }
        ast::Item::Trait(t) => {
            offset_span(&mut t.span, delta);
            for m in &mut t.methods {
                offset_span(&mut m.span, delta);
                for (_, ty, span) in &mut m.params {
                    offset_type(ty, delta);
                    offset_span(span, delta);
                }
                offset_type(&mut m.ret, delta);
            }
        }
        ast::Item::TypeAlias(a) => {
            offset_span(&mut a.span, delta);
            offset_type(&mut a.ty, delta);
        }
        ast::Item::Class(c) => {
            offset_span(&mut c.span, delta);
            if let Some((_, span)) = &mut c.parent {
                offset_span(span, delta);
            }
            for (_, span) in &mut c.implements {
                offset_span(span, delta);
            }
            for field in &mut c.fields {
                offset_span(&mut field.span, delta);
                offset_type(&mut field.ty, delta);
                if let Some(default) = &mut field.default {
                    offset_expr(default, delta);
                }
            }
            for method in &mut c.methods {
                offset_fn(&mut method.decl, delta);
            }
            for inv in &mut c.invariants {
                offset_expr(inv, delta);
            }
        }
        // Source-preserving-parse items never reach import
        // loading, but offsetting stays total.
        ast::Item::Macro(m) => {
            offset_span(&mut m.span, delta);
            offset_expr(&mut m.body, delta);
        }
        ast::Item::Actor(a) => {
            offset_span(&mut a.span, delta);
            for (_, t, span) in &mut a.fields {
                offset_type(t, delta);
                offset_span(span, delta);
            }
            for method in &mut a.methods {
                offset_fn(method, delta);
            }
        }
    }
}

fn offset_block(b: &mut ast::Block, delta: i64) {
    offset_span(&mut b.span, delta);
    for s in &mut b.stmts {
        offset_stmt(s, delta);
    }
    if let Some(tail) = &mut b.tail {
        offset_expr(tail, delta);
    }
}

fn offset_stmt(s: &mut ast::Stmt, delta: i64) {
    match s {
        ast::Stmt::Let {
            span, ty, value, ..
        } => {
            offset_span(span, delta);
            if let Some(t) = ty {
                offset_type(t, delta);
            }
            offset_expr(value, delta);
        }
        ast::Stmt::Assign {
            place, value, span, ..
        } => {
            offset_span(span, delta);
            offset_expr(place, delta);
            offset_expr(value, delta);
        }
        ast::Stmt::Return(e, span) => {
            offset_span(span, delta);
            if let Some(e) = e {
                offset_expr(e, delta);
            }
        }
        ast::Stmt::Break(_, span) | ast::Stmt::Continue(_, span) => offset_span(span, delta),
        ast::Stmt::If {
            cond,
            then,
            els,
            span,
        } => {
            offset_span(span, delta);
            offset_expr(cond, delta);
            offset_block(then, delta);
            if let Some(els) = els {
                match &mut **els {
                    ast::StmtOrBlock::Block(b) => offset_block(b, delta),
                    ast::StmtOrBlock::If(inner) => offset_stmt(inner, delta),
                }
            }
        }
        ast::Stmt::While {
            cond, body, span, ..
        } => {
            offset_span(span, delta);
            offset_expr(cond, delta);
            offset_block(body, delta);
        }
        ast::Stmt::For {
            span,
            from,
            to,
            body,
            ..
        } => {
            offset_span(span, delta);
            offset_expr(from, delta);
            offset_expr(to, delta);
            offset_block(body, delta);
        }
        ast::Stmt::ForEach {
            span, iter, body, ..
        } => {
            offset_span(span, delta);
            offset_expr(iter, delta);
            offset_block(body, delta);
        }
        ast::Stmt::LetTuple { span, value, .. } => {
            offset_span(span, delta);
            offset_expr(value, delta);
        }
        ast::Stmt::Expr(e) => offset_expr(e, delta),
        ast::Stmt::GuardLet {
            span, value, els, ..
        } => {
            offset_span(span, delta);
            offset_expr(value, delta);
            offset_block(els, delta);
        }
        ast::Stmt::IfLet {
            span,
            segs,
            then,
            els,
        } => {
            offset_span(span, delta);
            for seg in segs {
                match seg {
                    ast::LetChainSeg::Pattern(_, scrut, seg_span) => {
                        offset_span(seg_span, delta);
                        offset_expr(scrut, delta);
                    }
                    ast::LetChainSeg::Cond(cond) => offset_expr(cond, delta),
                }
            }
            offset_block(then, delta);
            if let Some(els) = els {
                match &mut **els {
                    ast::StmtOrBlock::Block(b) => offset_block(b, delta),
                    ast::StmtOrBlock::If(inner) => offset_stmt(inner, delta),
                }
            }
        }
        ast::Stmt::WhileLet {
            span, segs, body, ..
        } => {
            offset_span(span, delta);
            for seg in segs {
                match seg {
                    ast::LetChainSeg::Pattern(_, scrut, seg_span) => {
                        offset_span(seg_span, delta);
                        offset_expr(scrut, delta);
                    }
                    ast::LetChainSeg::Cond(cond) => offset_expr(cond, delta),
                }
            }
            offset_block(body, delta);
        }
        ast::Stmt::LetPattern {
            span, value, els, ..
        } => {
            offset_span(span, delta);
            offset_expr(value, delta);
            if let Some(els) = els {
                offset_block(els, delta);
            }
        }
        ast::Stmt::LocalFn(decl) => {
            offset_span(&mut decl.span, delta);
            offset_block(&mut decl.body, delta);
        }
    }
}

fn offset_expr(e: &mut ast::Expr, delta: i64) {
    offset_span(&mut e.span, delta);
    match &mut e.kind {
        ast::ExprKind::Unary(_, inner) | ast::ExprKind::Try(inner) => offset_expr(inner, delta),
        ast::ExprKind::Binary(_, a, b) | ast::ExprKind::Index(a, b) => {
            offset_expr(a, delta);
            offset_expr(b, delta);
        }
        ast::ExprKind::Call(callee, args) => {
            offset_expr(callee, delta);
            for a in args {
                offset_expr(a, delta);
            }
        }
        ast::ExprKind::Field(recv, _) => offset_expr(recv, delta),
        ast::ExprKind::StructLit(_, fields) => {
            for (_, v, span) in fields {
                offset_span(span, delta);
                offset_expr(v, delta);
            }
        }
        ast::ExprKind::ListLit(items) | ast::ExprKind::TupleLit(items) => {
            for i in items {
                offset_expr(i, delta);
            }
        }
        ast::ExprKind::GenericCall(_, type_args, args) => {
            for t in type_args {
                offset_type(t, delta);
            }
            for a in args {
                offset_expr(a, delta);
            }
        }
        ast::ExprKind::Lambda { params, ret, body }
        | ast::ExprKind::AsyncLambda { params, ret, body } => {
            for (_, t, span) in params {
                if let Some(t) = t {
                    offset_type(t, delta);
                }
                offset_span(span, delta);
            }
            if let Some(t) = ret {
                offset_type(t, delta);
            }
            offset_expr(body, delta);
        }
        ast::ExprKind::If(cond, then, els) => {
            offset_expr(cond, delta);
            offset_block(then, delta);
            offset_block(els, delta);
        }
        ast::ExprKind::Match(scrut, arms) => {
            offset_expr(scrut, delta);
            for arm in arms {
                offset_span(&mut arm.span, delta);
                if let Some(g) = &mut arm.guard {
                    offset_expr(g, delta);
                }
                match &mut arm.body {
                    ast::ArmBody::Expr(e) => offset_expr(e, delta),
                    ast::ArmBody::Block(b) => offset_block(b, delta),
                }
            }
        }
        ast::ExprKind::Block(b) => offset_block(b, delta),
        ast::ExprKind::Await(inner) | ast::ExprKind::Yield(inner) => offset_expr(inner, delta),
        ast::ExprKind::Defer(b) => offset_block(b, delta),
        ast::ExprKind::Guard { cond, els } => {
            offset_expr(cond, delta);
            offset_block(els, delta);
        }
        ast::ExprKind::Select(arms) => {
            for arm in arms {
                offset_span(&mut arm.span, delta);
                match &mut arm.kind {
                    ast::SelectArmKind::Recv { channel, .. } => offset_expr(channel, delta),
                    ast::SelectArmKind::Send { channel, value, .. } => {
                        offset_expr(channel, delta);
                        offset_expr(value, delta);
                    }
                    ast::SelectArmKind::Timeout(e) => offset_expr(e, delta),
                    ast::SelectArmKind::Default => {}
                }
                offset_block(&mut arm.body, delta);
            }
        }
        _ => {}
    }
}

// ---- rich import renaming ----
// An alias/grouped import renames the imported declarations
// (selected names to their alias, everything else to a hidden
// unique prefix) and rewrites references among the imported
// items, so dependencies keep working without polluting the
// importer's namespace. Local bindings shadow top-level names
// and are never renamed.

type RenameMap = std::collections::HashMap<String, String>;

/// Closure24: rename the provider declaration names
/// encoded in a scope-set reference through `map`
/// (a copy rename: mangled/rich/renamed targets).
/// The written base name stays as written, for
/// diagnostics. A provider target renames by exact
/// key, by its pinned name, or by its base name.
fn rename_scope_set(name: &str, map: &RenameMap) -> Option<String> {
    let (base, targets) = scope_set_parts(name)?;
    let mut changed = false;
    let renamed: Vec<String> = targets
        .iter()
        .map(|target| {
            let new = map
                .get(target)
                .cloned()
                .or_else(|| {
                    target
                        .split_once("$pin$")
                        .and_then(|(pin_base, _)| map.get(pin_base).cloned())
                })
                .or_else(|| hidden_decl_base(target).and_then(|b| map.get(b).cloned()))
                .unwrap_or_else(|| target.clone());
            if new != *target {
                changed = true;
            }
            new
        })
        .collect();
    if changed {
        Some(scope_set_name(base, &renamed))
    } else {
        None
    }
}

fn rename_bound_name(name: &str, map: &RenameMap) -> Option<String> {
    // Trait uses may be encoded `Converter$Int`.
    if let Some((base, rest)) = name.split_once('$') {
        if let Some(new) = map.get(base) {
            return Some(format!("{new}${rest}"));
        }
    }
    map.get(name).cloned()
}

/// Closure22: rename a synthetic name that embeds a
/// declaration name (`$contract$Owner$method`,
/// `$invwrap$Class$method`, `$invariant$check$Class`,
/// `$static$Owner$field`, `$class$Name`, an actor's
/// `$Name$State`/`$Name$Msg`/`$Name$run`) through
/// `map`. Without this, two mangled copies of one
/// package emit identical synthetic names and
/// collide, and a subclass of a mangled parent calls
/// the plain copy's invariant check. The owner may
/// itself contain `$` (an already-mangled target),
/// so owner/method split at the last `$`.
fn rename_synthetic(name: &str, map: &RenameMap) -> Option<String> {
    for prefix in ["$contract$", "$invwrap$", "$static$"] {
        if let Some(rest) = name.strip_prefix(prefix) {
            if let Some((owner, tail)) = rest.rsplit_once('$') {
                if let Some(new) = map.get(owner) {
                    return Some(format!("{prefix}{new}${tail}"));
                }
            }
            return None;
        }
    }
    for prefix in ["$invariant$check$", "$class$"] {
        if let Some(owner) = name.strip_prefix(prefix) {
            if let Some(new) = map.get(owner) {
                return Some(format!("{prefix}{new}"));
            }
            return None;
        }
    }
    if let Some(rest) = name.strip_prefix('$') {
        for suffix in ["$State", "$Msg", "$run"] {
            if let Some(owner) = rest.strip_suffix(suffix) {
                if let Some(new) = map.get(owner) {
                    return Some(format!("${new}{suffix}"));
                }
            }
        }
    }
    None
}

fn rename_type(t: &mut ast::TypeExpr, map: &RenameMap) {
    match t {
        ast::TypeExpr::Named(name, _) => {
            if let Some(new) = map.get(name) {
                *name = new.clone();
            }
        }
        ast::TypeExpr::Option(inner, _) | ast::TypeExpr::List(inner, _) => rename_type(inner, map),
        ast::TypeExpr::Result(a, b, _) => {
            rename_type(a, map);
            rename_type(b, map);
        }
        ast::TypeExpr::Tuple(ts, _) => {
            for t in ts {
                rename_type(t, map);
            }
        }
        ast::TypeExpr::Generic(name, args, _) => {
            if !name.starts_with('$') && name != "Array" {
                if let Some(new) = rename_bound_name(name, map) {
                    *name = new;
                }
            }
            // Closure23: in `$assoc` (`alias::Box<Int>`)
            // the member name is not a plain reference:
            // renaming it here would hide it from the
            // alias rewrite that follows. The owner and
            // the type arguments rename normally.
            if name == "$assoc_bind" && args.len() >= 2 {
                // `dyn Iter<Item = T>`: the associated
                // name is not a plain reference.
                rename_type(&mut args[1], map);
            } else if name == "$dyn" && !args.is_empty() {
                if let ast::TypeExpr::Named(trait_name, _) = &mut args[0] {
                    if let Some(new) = rename_bound_name(trait_name, map) {
                        *trait_name = new;
                    }
                }
                for a in &mut args[1..] {
                    rename_type(a, map);
                }
            } else if name == "$assoc" && args.len() >= 2 {
                rename_type(&mut args[0], map);
                for a in &mut args[2..] {
                    rename_type(a, map);
                }
            } else if name == "$assoc_owner" && args.len() >= 2 {
                // `Box<Int>::Item`: only the owner type
                // renames; the member name is not a
                // plain reference.
                rename_type(&mut args[0], map);
            } else {
                for a in args {
                    rename_type(a, map);
                }
            }
        }
        ast::TypeExpr::Fn(params, ret, _) => {
            for p in params {
                rename_type(p, map);
            }
            rename_type(ret, map);
        }
        ast::TypeExpr::Ref(_, inner, _) => rename_type(inner, map),
    }
}

fn pattern_bindings(p: &ast::Pattern, out: &mut Vec<String>) {
    match p {
        ast::Pattern::Binding(n) => out.push(n.clone()),
        ast::Pattern::Variant(_, subs) => {
            for p in subs {
                pattern_bindings(p, out);
            }
        }
        ast::Pattern::Tuple(ps) | ast::Pattern::Or(ps) => {
            for p in ps {
                pattern_bindings(p, out);
            }
        }
        ast::Pattern::At(n, inner) => {
            out.push(n.clone());
            pattern_bindings(inner, out);
        }
        ast::Pattern::Struct { fields, .. } => {
            for (_, p) in fields {
                pattern_bindings(p, out);
            }
        }
        _ => {}
    }
}

fn rename_pattern(p: &mut ast::Pattern, map: &RenameMap) {
    match p {
        ast::Pattern::Variant(name, subs) => {
            if let Some((owner, variant)) = name.clone().split_once("::") {
                if let Some(new) = map.get(owner) {
                    *name = format!("{new}::{variant}");
                }
            }
            for p in subs {
                rename_pattern(p, map);
            }
        }
        ast::Pattern::Tuple(ps) | ast::Pattern::Or(ps) => {
            for p in ps {
                rename_pattern(p, map);
            }
        }
        ast::Pattern::At(_, inner) => rename_pattern(inner, map),
        ast::Pattern::Struct { name, fields, .. } => {
            if let Some(new) = map.get(name) {
                *name = new.clone();
            }
            for (_, p) in fields {
                rename_pattern(p, map);
            }
        }
        _ => {}
    }
}

fn rename_block(b: &mut ast::Block, map: &RenameMap, bound: &mut Vec<String>) {
    let saved = bound.len();
    for s in &mut b.stmts {
        rename_stmt(s, map, bound);
    }
    if let Some(tail) = &mut b.tail {
        rename_expr(tail, map, bound);
    }
    bound.truncate(saved);
}

fn rename_stmt(s: &mut ast::Stmt, map: &RenameMap, bound: &mut Vec<String>) {
    match s {
        ast::Stmt::Let {
            name, ty, value, ..
        } => {
            if let Some(t) = ty {
                rename_type(t, map);
            }
            rename_expr(value, map, bound);
            bound.push(name.clone());
        }
        ast::Stmt::Assign { place, value, .. } => {
            rename_expr(place, map, bound);
            rename_expr(value, map, bound);
        }
        ast::Stmt::Return(e, _) => {
            if let Some(e) = e {
                rename_expr(e, map, bound);
            }
        }
        ast::Stmt::If {
            cond, then, els, ..
        } => {
            rename_expr(cond, map, bound);
            rename_block(then, map, bound);
            if let Some(els) = els {
                match &mut **els {
                    ast::StmtOrBlock::Block(b) => rename_block(b, map, bound),
                    ast::StmtOrBlock::If(inner) => rename_stmt(inner, map, bound),
                }
            }
        }
        ast::Stmt::While {
            cond,
            body,
            invariants,
            variant,
            ..
        } => {
            rename_expr(cond, map, bound);
            for e in invariants {
                rename_expr(e, map, bound);
            }
            if let Some(e) = variant {
                rename_expr(e, map, bound);
            }
            rename_block(body, map, bound);
        }
        ast::Stmt::For {
            name,
            from,
            to,
            body,
            invariants,
            variant,
            ..
        } => {
            rename_expr(from, map, bound);
            rename_expr(to, map, bound);
            for e in invariants {
                rename_expr(e, map, bound);
            }
            if let Some(e) = variant {
                rename_expr(e, map, bound);
            }
            bound.push(name.clone());
            rename_block(body, map, bound);
            bound.pop();
        }
        ast::Stmt::ForEach {
            name,
            pattern,
            iter,
            body,
            invariants,
            variant,
            ..
        } => {
            rename_expr(iter, map, bound);
            for e in invariants {
                rename_expr(e, map, bound);
            }
            if let Some(e) = variant {
                rename_expr(e, map, bound);
            }
            // Closure63-a: pattern bindings are bound
            // in the body, not renamed imports.
            let saved = bound.len();
            match pattern {
                Some(pat) => bound.extend(pat.binding_names()),
                None => bound.push(name.clone()),
            }
            rename_block(body, map, bound);
            bound.truncate(saved);
        }
        ast::Stmt::LetTuple { names, value, .. } => {
            rename_expr(value, map, bound);
            bound.extend(names.iter().cloned());
        }
        ast::Stmt::Expr(e) => rename_expr(e, map, bound),
        ast::Stmt::GuardLet {
            name, value, els, ..
        } => {
            rename_expr(value, map, bound);
            bound.push(name.clone());
            rename_block(els, map, bound);
            bound.pop();
        }
        ast::Stmt::IfLet {
            segs, then, els, ..
        } => {
            for seg in segs {
                match seg {
                    ast::LetChainSeg::Pattern(_, scrut, _) => rename_expr(scrut, map, bound),
                    ast::LetChainSeg::Cond(cond) => rename_expr(cond, map, bound),
                }
            }
            rename_block(then, map, bound);
            if let Some(els) = els {
                match &mut **els {
                    ast::StmtOrBlock::Block(b) => rename_block(b, map, bound),
                    ast::StmtOrBlock::If(inner) => rename_stmt(inner, map, bound),
                }
            }
        }
        ast::Stmt::WhileLet { segs, body, .. } => {
            for seg in segs {
                match seg {
                    ast::LetChainSeg::Pattern(_, scrut, _) => rename_expr(scrut, map, bound),
                    ast::LetChainSeg::Cond(cond) => rename_expr(cond, map, bound),
                }
            }
            rename_block(body, map, bound);
        }
        ast::Stmt::LetPattern { value, els, .. } => {
            rename_expr(value, map, bound);
            if let Some(els) = els {
                rename_block(els, map, bound);
            }
        }
        ast::Stmt::LocalFn(decl) => rename_fn(decl, map),
        ast::Stmt::Break(..) | ast::Stmt::Continue(..) => {}
    }
}

fn rename_expr(e: &mut ast::Expr, map: &RenameMap, bound: &mut Vec<String>) {
    match &mut e.kind {
        ast::ExprKind::Name(name) => {
            if !bound.iter().any(|b| b == name) {
                // Closure24: a reflection form in a
                // macro body encodes its seed lookup
                // key (`$reflect$\u{1}lookup\u{1}arity
                // \u{1}display`); rename the lookup
                // through the copy map (exact key,
                // then the member of a qualified
                // lookup) so it binds the copy's
                // reflection seed wherever the macro
                // expands. The display form is kept.
                if let Some(rest) = name.clone().strip_prefix("$reflect$\u{1}") {
                    let parts: Vec<&str> = rest.split('\u{1}').collect();
                    if parts.len() == 3 {
                        let lookup = parts[0];
                        let new_lookup = map.get(lookup).cloned().or_else(|| {
                            lookup
                                .split_once('$')
                                .and_then(|(_, member)| map.get(member).cloned())
                        });
                        if let Some(new_lookup) = new_lookup {
                            *name = format!(
                                "$reflect$\u{1}{new_lookup}\u{1}{}\u{1}{}",
                                parts[1], parts[2]
                            );
                        }
                    }
                } else if let Some(new) = map.get(name) {
                    *name = new.clone();
                } else if let Some(new) = rename_scope_set(name, map) {
                    *name = new;
                } else if let Some(new) = rename_synthetic(name, map) {
                    *name = new;
                }
            }
        }
        ast::ExprKind::Qualified(parts) => {
            if parts.len() >= 2 {
                if let Some(new) = map.get(&parts[0]) {
                    parts[0] = new.clone();
                }
            }
        }
        ast::ExprKind::Unary(_, inner)
        | ast::ExprKind::Try(inner)
        | ast::ExprKind::Await(inner)
        | ast::ExprKind::Yield(inner)
        | ast::ExprKind::YieldFrom(inner)
        | ast::ExprKind::Spread(inner) => rename_expr(inner, map, bound),
        ast::ExprKind::Binary(_, a, b)
        | ast::ExprKind::Index(a, b)
        | ast::ExprKind::Coalesce(a, b)
        | ast::ExprKind::Pipeline(a, b) => {
            rename_expr(a, map, bound);
            rename_expr(b, map, bound);
        }
        ast::ExprKind::Call(callee, args) => {
            rename_expr(callee, map, bound);
            for a in args {
                rename_expr(a, map, bound);
            }
        }
        ast::ExprKind::Field(recv, field) => {
            if let Some(new) = rename_synthetic(field, map) {
                *field = new;
            }
            rename_expr(recv, map, bound);
        }
        ast::ExprKind::StructLit(name, fields) => {
            if let Some(new) = map.get(name) {
                *name = new.clone();
            }
            for (_, v, _) in fields {
                rename_expr(v, map, bound);
            }
        }
        ast::ExprKind::ListLit(items)
        | ast::ExprKind::TupleLit(items)
        | ast::ExprKind::SpreadList(items) => {
            for i in items {
                rename_expr(i, map, bound);
            }
        }
        ast::ExprKind::GenericCall(name, type_args, args) => {
            if !bound.iter().any(|b| b == name) {
                if let Some(new) = map.get(name) {
                    *name = new.clone();
                } else if let Some(new) = rename_scope_set(name, map) {
                    *name = new;
                }
            }
            for t in type_args {
                rename_type(t, map);
            }
            for a in args {
                rename_expr(a, map, bound);
            }
        }
        ast::ExprKind::Lambda { params, ret, body }
        | ast::ExprKind::AsyncLambda { params, ret, body } => {
            for (_, t, _) in params.iter_mut() {
                if let Some(t) = t {
                    rename_type(t, map);
                }
            }
            if let Some(t) = ret {
                rename_type(t, map);
            }
            let saved = bound.len();
            bound.extend(params.iter().map(|(n, _, _)| n.clone()));
            rename_expr(body, map, bound);
            bound.truncate(saved);
        }
        ast::ExprKind::If(cond, then, els) => {
            rename_expr(cond, map, bound);
            rename_block(then, map, bound);
            rename_block(els, map, bound);
        }
        ast::ExprKind::Match(scrut, arms) | ast::ExprKind::When(scrut, arms) => {
            rename_expr(scrut, map, bound);
            for arm in arms {
                rename_pattern(&mut arm.pattern, map);
                let saved = bound.len();
                let mut binds = Vec::new();
                pattern_bindings(&arm.pattern, &mut binds);
                bound.extend(binds);
                if let Some(g) = &mut arm.guard {
                    rename_expr(g, map, bound);
                }
                match &mut arm.body {
                    ast::ArmBody::Expr(e) => rename_expr(e, map, bound),
                    ast::ArmBody::Block(b) => rename_block(b, map, bound),
                }
                bound.truncate(saved);
            }
        }
        ast::ExprKind::Block(b) | ast::ExprKind::Defer(b) => rename_block(b, map, bound),
        ast::ExprKind::Guard { cond, els } => {
            rename_expr(cond, map, bound);
            rename_block(els, map, bound);
        }
        ast::ExprKind::Select(arms) => {
            for arm in arms {
                match &mut arm.kind {
                    ast::SelectArmKind::Recv { channel, .. } => rename_expr(channel, map, bound),
                    ast::SelectArmKind::Send { channel, value, .. } => {
                        rename_expr(channel, map, bound);
                        rename_expr(value, map, bound);
                    }
                    ast::SelectArmKind::Timeout(e) => rename_expr(e, map, bound),
                    ast::SelectArmKind::Default => {}
                }
                rename_block(&mut arm.body, map, bound);
            }
        }
        ast::ExprKind::MacroCall(_, args) => {
            for a in args {
                rename_expr(a, map, bound);
            }
        }
        ast::ExprKind::NamedArg(_, v) => rename_expr(v, map, bound),
        ast::ExprKind::SafeNav(recv, _, args) => {
            rename_expr(recv, map, bound);
            if let Some(args) = args {
                for a in args {
                    rename_expr(a, map, bound);
                }
            }
        }
        _ => {}
    }
}

fn rename_bounds(params: &mut [(String, Option<String>)], map: &RenameMap) {
    for (_, bound) in params {
        if let Some(b) = bound {
            *b = b
                .split('+')
                .map(|one| {
                    // Closure30-a: the binding type
                    // renames like any type reference;
                    // the associated-type name does not.
                    let one = ast::map_bound_assoc_types(one, &mut |t| rename_type(t, map));
                    let (trait_use, binds) = match one.split_once('#') {
                        Some((t, rest)) => (t.to_string(), Some(rest.to_string())),
                        None => (one, None),
                    };
                    let trait_use = rename_bound_name(&trait_use, map).unwrap_or(trait_use);
                    match binds {
                        Some(rest) => format!("{trait_use}#{rest}"),
                        None => trait_use,
                    }
                })
                .collect::<Vec<_>>()
                .join("+");
        }
    }
}

fn rename_fn(f: &mut ast::FnDecl, map: &RenameMap) {
    rename_bounds(&mut f.type_params, map);
    for (_, t, _) in &mut f.params {
        rename_type(t, map);
    }
    rename_type(&mut f.ret, map);
    for d in f.defaults.iter_mut().flatten() {
        rename_expr(d, map, &mut Vec::new());
    }
    for e in &mut f.requires {
        rename_expr(e, map, &mut Vec::new());
    }
    for e in &mut f.ensures {
        rename_expr(e, map, &mut Vec::new());
    }
    let mut bound: Vec<String> = f.params.iter().map(|(n, _, _)| n.clone()).collect();
    rename_block(&mut f.body, map, &mut bound);
}

fn decl_name(item: &ast::Item) -> Option<String> {
    // Traits keep their names under rich imports: checker
    // semantics for Clone/Default are keyed by trait name,
    // and a trait name alone grants no values.
    match item {
        ast::Item::Fn(f) if !f.name.starts_with('$') || hidden_decl_base(&f.name).is_some() => {
            Some(f.name.clone())
        }
        ast::Item::Struct(s) => Some(s.name.clone()),
        ast::Item::Enum(e) => Some(e.name.clone()),
        ast::Item::Const(c) if !c.name.starts_with('$') => Some(c.name.clone()),
        ast::Item::TypeAlias(a) => Some(a.name.clone()),
        ast::Item::Class(c) => Some(c.name.clone()),
        ast::Item::Macro(m) => Some(m.name.clone()),
        ast::Item::Actor(a) => Some(a.name.clone()),
        _ => None,
    }
}

fn rename_item(item: &mut ast::Item, map: &RenameMap) {
    match item {
        ast::Item::Import(..) => {}
        ast::Item::Fn(f) => {
            if let Some(new) = map.get(&f.name) {
                f.name = new.clone();
            } else if let Some(new) = rename_synthetic(&f.name.clone(), map) {
                f.name = new;
            }
            rename_fn(f, map);
        }
        ast::Item::Struct(s) => {
            if let Some(new) = map.get(&s.name) {
                s.name = new.clone();
            } else if let Some(new) = rename_synthetic(&s.name.clone(), map) {
                s.name = new;
            }
            for (_, t, _) in &mut s.fields {
                rename_type(t, map);
            }
            for (_, _, t, init, _) in &mut s.special_fields {
                rename_type(t, map);
                rename_expr(init, map, &mut Vec::new());
            }
        }
        ast::Item::Enum(e) => {
            if let Some(new) = map.get(&e.name) {
                e.name = new.clone();
            } else if let Some(new) = rename_synthetic(&e.name.clone(), map) {
                e.name = new;
            }
            for (_, payload, _) in &mut e.variants {
                for t in payload {
                    rename_type(t, map);
                }
            }
        }
        ast::Item::Const(c) => {
            if let Some(new) = map.get(&c.name) {
                c.name = new.clone();
            } else if let Some(rest) = c.name.clone().strip_prefix("$static$") {
                if let Some((owner, field)) = rest.split_once('$') {
                    if let Some(new) = map.get(owner) {
                        c.name = format!("$static${new}${field}");
                    }
                }
            } else if let Some(rest) = c.name.clone().strip_prefix("$class$") {
                if let Some(new) = map.get(rest) {
                    c.name = format!("$class${new}");
                }
            } else if c.name.starts_with("$meta$") {
                // `$meta$<kind>$<key>`: key may start with a
                // renamed declaration (`Type$method`, `fn`,
                // `Type$type`, `Type$field$f`). Closure16-e
                // fix: the old splitn(3) took `meta` as the
                // kind and `deprecated` as the key head, so
                // deprecation was silently lost under alias /
                // names imports.
                if let Some(rest) = c.name.clone().strip_prefix("$meta$") {
                    if let Some((kind, key)) = rest.split_once('$') {
                        // Closure23r2: a pinned overload's
                        // record key is `pick$pin$a`; the
                        // pin segment is not part of the
                        // renamed identity.
                        if let Some((base, pin_rest)) = key.split_once("$pin$") {
                            let tail = pin_rest.split_once('$').map(|(_, tail)| tail.to_string());
                            let new = map
                                .get(key)
                                .or_else(|| {
                                    map.get(&format!(
                                        "{base}$pin${}",
                                        pin_rest.split('$').next().unwrap_or("")
                                    ))
                                })
                                .or_else(|| map.get(base));
                            if let Some(new) = new {
                                c.name = match tail {
                                    Some(t) => format!("$meta${kind}${new}${t}"),
                                    None => format!("$meta${kind}${new}"),
                                };
                            }
                        } else {
                            let (head, tail) = match key.split_once('$') {
                                Some((h, t)) => (h, Some(t)),
                                None => (key, None),
                            };
                            if let Some(new) = map.get(head) {
                                c.name = match tail {
                                    Some(t) => format!("$meta${kind}${new}${t}"),
                                    None => format!("$meta${kind}${new}"),
                                };
                            }
                        }
                    }
                }
            }
            rename_type(&mut c.ty, map);
            rename_expr(&mut c.value, map, &mut Vec::new());
        }
        ast::Item::Impl(im) => {
            if let Some(new) = map.get(&im.type_name) {
                im.type_name = new.clone();
            }
            if let Some(t) = &mut im.trait_name {
                if let Some(new) = rename_bound_name(t, map) {
                    *t = new;
                }
            }
            for (_, t, _) in &mut im.assoc_types {
                rename_type(t, map);
            }
            for (_, t, init, _) in &mut im.companion_statics {
                rename_type(t, map);
                rename_expr(init, map, &mut Vec::new());
            }
            for m in &mut im.methods {
                if let Some(new) = rename_synthetic(&m.name.clone(), map) {
                    m.name = new;
                }
                rename_fn(m, map);
            }
        }
        ast::Item::Trait(t) => {
            if let Some(new) = map.get(&t.name) {
                t.name = new.clone();
            }
            for sup in &mut t.supertraits {
                if let Some(new) = rename_bound_name(&sup.name, map) {
                    sup.name = new;
                }
                for a in &mut sup.args {
                    rename_type(a, map);
                }
                for (_, aty, _) in &mut sup.assoc {
                    rename_type(aty, map);
                }
            }
            for (_, default, _) in &mut t.assoc_types {
                if let Some(d) = default {
                    rename_type(d, map);
                }
            }
            for m in &mut t.methods {
                rename_bounds(&mut m.type_params, map);
                for (_, ty, _) in &mut m.params {
                    rename_type(ty, map);
                }
                rename_type(&mut m.ret, map);
            }
        }
        ast::Item::TypeAlias(a) => {
            if let Some(new) = map.get(&a.name) {
                a.name = new.clone();
            }
            rename_type(&mut a.ty, map);
        }
        ast::Item::Macro(m) => {
            if let Some(new) = map.get(&m.name) {
                m.name = new.clone();
            }
            rename_expr(&mut m.body, map, &mut Vec::new());
        }
        ast::Item::Actor(a) => {
            if let Some(new) = map.get(&a.name) {
                a.name = new.clone();
            }
            for (_, t, _) in &mut a.fields {
                rename_type(t, map);
            }
            for m in &mut a.methods {
                rename_fn(m, map);
            }
        }
        ast::Item::Class(c) => {
            if let Some(new) = map.get(&c.name) {
                c.name = new.clone();
            }
            rename_bounds(&mut c.type_params, map);
            if let Some((parent, _)) = &mut c.parent {
                if let Some(new) = map.get(parent) {
                    *parent = new.clone();
                }
            }
            for t in &mut c.parent_args {
                rename_type(t, map);
            }
            for (t, _) in &mut c.implements {
                if let Some(new) = rename_bound_name(t, map) {
                    *t = new;
                }
            }
            for field in &mut c.fields {
                rename_type(&mut field.ty, map);
                if let Some(d) = &mut field.default {
                    rename_expr(d, map, &mut Vec::new());
                }
            }
            for method in &mut c.methods {
                if let Some(new) = rename_synthetic(&method.decl.name.clone(), map) {
                    method.decl.name = new;
                }
                rename_fn(&mut method.decl, map);
            }
            for inv in &mut c.invariants {
                rename_expr(inv, map, &mut Vec::new());
            }
        }
    }
}

/// Rewrite `alias::name` references in the importer's own
/// items to the declaration `map[name]` (closure22:
/// the target is per-name, because a plain import's
/// qualified form may reach a plain copy, a mangled
/// copy under a different prefix, or a re-exported
/// declaration), and `alias::Type` in type position
/// likewise. A name the map does not carry is left
/// alone (it may be a type path of the importer's
/// own).
fn rewrite_alias_refs(items: &mut [ast::Item], alias: &str, map: &RenameMap) {
    // Closure23: a qualified trait name as stored
    // (`alias::Show`, generic-encoded
    // `alias::Show$Int`) rewrites to its target.
    fn trait_name(name: &mut String, alias: &str, map: &RenameMap) {
        if let Some(rest) = name
            .strip_prefix(&format!("{alias}::"))
            .map(|rest| rest.to_string())
        {
            let (member, suffix) = match rest.split_once('$') {
                Some((member, suffix)) => (member.to_string(), format!("${suffix}")),
                None => (rest, String::new()),
            };
            // Closure28-c: longest chained key
            // (`m::lib::Thing`, `m::lib::Box$Int`).
            let segments: Vec<&str> = member.split("::").collect();
            for take in (1..=segments.len()).rev() {
                let key = segments[..take].join("::");
                if let Some(target) = map.get(&key) {
                    let rest = if take < segments.len() {
                        format!("::{}", segments[take..].join("::"))
                    } else {
                        String::new()
                    };
                    *name = format!("{target}{rest}{suffix}");
                    return;
                }
            }
        }
    }
    fn bounds(params: &mut [(String, Option<String>)], alias: &str, map: &RenameMap) {
        for (_, bound) in params {
            if let Some(bound) = bound {
                *bound = bound
                    .split('+')
                    .map(|one| {
                        // Closure30-a: rewrite a qualified
                        // binding type (`Item = b::MyType`)
                        // through the alias map; the
                        // associated-type name stays.
                        let one = ast::map_bound_assoc_types(one, &mut |t| ty(t, alias, map));
                        let (mut trait_use, binds) = match one.split_once('#') {
                            Some((t, rest)) => (t.to_string(), Some(rest.to_string())),
                            None => (one, None),
                        };
                        trait_name(&mut trait_use, alias, map);
                        match binds {
                            Some(rest) => format!("{trait_use}#{rest}"),
                            None => trait_use,
                        }
                    })
                    .collect::<Vec<_>>()
                    .join("+");
            }
        }
    }
    fn expr(e: &mut ast::Expr, alias: &str, map: &RenameMap) {
        if let ast::ExprKind::Qualified(parts) = &e.kind {
            if parts.len() >= 2 && parts[0] == alias {
                // Closure28-c: longest chained key
                // first (`m::lib::helper` binds the
                // `lib::helper` entry of m's map, the
                // alias re-export), then the plain
                // member (`m::Enum::Variant`).
                for take in (1..parts.len()).rev() {
                    let key = parts[1..=take].join("::");
                    if let Some(target) = map.get(&key) {
                        if take == parts.len() - 1 {
                            e.kind = ast::ExprKind::Name(target.clone());
                        } else {
                            let mut rest = vec![target.clone()];
                            rest.extend(parts[take + 1..].iter().cloned());
                            e.kind = ast::ExprKind::Qualified(rest);
                        }
                        return;
                    }
                }
            }
        }
        // A subclass of a qualified parent calls the
        // parent's invariant check by its synthetic
        // name; point it at the actual target class.
        if let ast::ExprKind::Field(_, field) = &mut e.kind {
            if let Some(owner) = field
                .strip_prefix("$invariant$check$")
                .and_then(|rest| rest.strip_prefix(&format!("{alias}$")))
                .map(|owner| owner.to_string())
            {
                if let Some(target) = map.get(&owner) {
                    *field = format!("$invariant$check${target}");
                }
            }
        }
        // Reuse the rename walker with an empty map for
        // traversal by handling children through a marker:
        // simpler to walk with rename_expr on a map that
        // maps nothing but recurse here for Qualified.
        match &mut e.kind {
            ast::ExprKind::Call(callee, args) => {
                expr(callee, alias, map);
                for a in args {
                    expr(a, alias, map);
                }
            }
            ast::ExprKind::Field(recv, _) => expr(recv, alias, map),
            ast::ExprKind::Binary(_, a, b) | ast::ExprKind::Index(a, b) => {
                expr(a, alias, map);
                expr(b, alias, map);
            }
            ast::ExprKind::Unary(_, inner)
            | ast::ExprKind::Try(inner)
            | ast::ExprKind::Await(inner) => expr(inner, alias, map),
            ast::ExprKind::ListLit(items) | ast::ExprKind::TupleLit(items) => {
                for i in items {
                    expr(i, alias, map);
                }
            }
            ast::ExprKind::StructLit(name, fields) => {
                // Closure23: `alias::Box { v: 1 }`.
                trait_name(name, alias, map);
                for (_, v, _) in fields {
                    expr(v, alias, map);
                }
            }
            ast::ExprKind::Block(b) => block(b, alias, map),
            ast::ExprKind::If(cond, then, els) => {
                expr(cond, alias, map);
                block(then, alias, map);
                block(els, alias, map);
            }
            ast::ExprKind::Match(scrut, arms) | ast::ExprKind::When(scrut, arms) => {
                expr(scrut, alias, map);
                for arm in arms {
                    pattern(&mut arm.pattern, alias, map);
                    if let Some(g) = &mut arm.guard {
                        expr(g, alias, map);
                    }
                    match &mut arm.body {
                        ast::ArmBody::Expr(e) => expr(e, alias, map),
                        ast::ArmBody::Block(b) => block(b, alias, map),
                    }
                }
            }
            ast::ExprKind::Lambda { body, .. } | ast::ExprKind::AsyncLambda { body, .. } => {
                expr(body, alias, map)
            }
            ast::ExprKind::Coalesce(a, b) | ast::ExprKind::Pipeline(a, b) => {
                expr(a, alias, map);
                expr(b, alias, map);
            }
            ast::ExprKind::Yield(inner)
            | ast::ExprKind::YieldFrom(inner)
            | ast::ExprKind::Spread(inner) => expr(inner, alias, map),
            ast::ExprKind::SpreadList(items) => {
                for i in items {
                    expr(i, alias, map);
                }
            }
            ast::ExprKind::Defer(b) => block(b, alias, map),
            ast::ExprKind::Guard { cond, els } => {
                expr(cond, alias, map);
                block(els, alias, map);
            }
            ast::ExprKind::NamedArg(_, v) => expr(v, alias, map),
            ast::ExprKind::SafeNav(recv, _, args) => {
                expr(recv, alias, map);
                if let Some(args) = args {
                    for a in args {
                        expr(a, alias, map);
                    }
                }
            }
            ast::ExprKind::Select(arms) => {
                for arm in arms {
                    match &mut arm.kind {
                        ast::SelectArmKind::Recv { channel, .. } => expr(channel, alias, map),
                        ast::SelectArmKind::Send { channel, value, .. } => {
                            expr(channel, alias, map);
                            expr(value, alias, map);
                        }
                        ast::SelectArmKind::Timeout(e) => expr(e, alias, map),
                        ast::SelectArmKind::Default => {}
                    }
                    block(&mut arm.body, alias, map);
                }
            }
            ast::ExprKind::GenericCall(name, type_args, args) => {
                // Closure23: `alias::pick::<Int>(...)`.
                trait_name(name, alias, map);
                for t in type_args {
                    ty(t, alias, map);
                }
                for a in args {
                    expr(a, alias, map);
                }
            }
            ast::ExprKind::MacroCall(_, args) => {
                for a in args {
                    expr(a, alias, map);
                }
            }
            _ => {}
        }
    }
    fn pattern(p: &mut ast::Pattern, alias: &str, map: &RenameMap) {
        match p {
            ast::Pattern::Variant(name, subs) => {
                // Longest chained key, variant remainder
                // preserved (`m::lib::Enum::Var`).
                trait_name(name, alias, map);
                for sub in subs {
                    pattern(sub, alias, map);
                }
            }
            ast::Pattern::Struct { name, fields, .. } => {
                trait_name(name, alias, map);
                for (_, sub) in fields {
                    pattern(sub, alias, map);
                }
            }
            ast::Pattern::Tuple(ps) | ast::Pattern::Or(ps) => {
                for sub in ps {
                    pattern(sub, alias, map);
                }
            }
            ast::Pattern::At(_, inner) => pattern(inner, alias, map),
            _ => {}
        }
    }
    fn block(b: &mut ast::Block, alias: &str, map: &RenameMap) {
        for s in &mut b.stmts {
            stmt(s, alias, map);
        }
        if let Some(t) = &mut b.tail {
            expr(t, alias, map);
        }
    }
    fn stmt(s: &mut ast::Stmt, alias: &str, map: &RenameMap) {
        match s {
            ast::Stmt::Let { ty: t, value, .. } => {
                if let Some(t) = t {
                    ty(t, alias, map);
                }
                expr(value, alias, map);
            }
            ast::Stmt::Assign { place, value, .. } => {
                expr(place, alias, map);
                expr(value, alias, map);
            }
            ast::Stmt::Return(Some(e), _) => {
                expr(e, alias, map);
            }
            ast::Stmt::Return(None, _) => {}
            ast::Stmt::Expr(e) => expr(e, alias, map),
            ast::Stmt::If {
                cond, then, els, ..
            } => {
                expr(cond, alias, map);
                block(then, alias, map);
                if let Some(els) = els {
                    match &mut **els {
                        ast::StmtOrBlock::Block(b) => block(b, alias, map),
                        ast::StmtOrBlock::If(inner) => stmt(inner, alias, map),
                    }
                }
            }
            ast::Stmt::While { cond, body, .. } => {
                expr(cond, alias, map);
                block(body, alias, map);
            }
            ast::Stmt::For { from, to, body, .. } => {
                expr(from, alias, map);
                expr(to, alias, map);
                block(body, alias, map);
            }
            ast::Stmt::ForEach { iter, body, .. } => {
                expr(iter, alias, map);
                block(body, alias, map);
            }
            ast::Stmt::LetTuple { value, .. } => expr(value, alias, map),
            // Closure23 audit: qualified references in
            // these statement forms were not rewritten.
            ast::Stmt::GuardLet { value, els, .. } => {
                expr(value, alias, map);
                block(els, alias, map);
            }
            ast::Stmt::IfLet {
                segs, then, els, ..
            } => {
                for seg in segs {
                    match seg {
                        ast::LetChainSeg::Pattern(pat, scrut, _) => {
                            pattern(pat, alias, map);
                            expr(scrut, alias, map);
                        }
                        ast::LetChainSeg::Cond(cond) => expr(cond, alias, map),
                    }
                }
                block(then, alias, map);
                if let Some(els) = els {
                    match &mut **els {
                        ast::StmtOrBlock::Block(b) => block(b, alias, map),
                        ast::StmtOrBlock::If(inner) => stmt(inner, alias, map),
                    }
                }
            }
            ast::Stmt::WhileLet { segs, body, .. } => {
                for seg in segs {
                    match seg {
                        ast::LetChainSeg::Pattern(pat, scrut, _) => {
                            pattern(pat, alias, map);
                            expr(scrut, alias, map);
                        }
                        ast::LetChainSeg::Cond(cond) => expr(cond, alias, map),
                    }
                }
                block(body, alias, map);
            }
            ast::Stmt::LetPattern {
                pattern: pat,
                value,
                els,
                ..
            } => {
                pattern(pat, alias, map);
                expr(value, alias, map);
                if let Some(els) = els {
                    block(els, alias, map);
                }
            }
            ast::Stmt::LocalFn(decl) => {
                bounds(&mut decl.type_params, alias, map);
                for (_, t, _) in &mut decl.params {
                    ty(t, alias, map);
                }
                ty(&mut decl.ret, alias, map);
                block(&mut decl.body, alias, map);
            }
            _ => {}
        }
    }
    fn ty(t: &mut ast::TypeExpr, alias: &str, map: &RenameMap) {
        match t {
            ast::TypeExpr::Generic(name, args, span) if name == "$assoc" => {
                // Closure23: `alias::Box<Int>` carries
                // its type arguments after owner/member.
                let qualified = match args.as_slice() {
                    [ast::TypeExpr::Named(owner, _), ast::TypeExpr::Named(member, _), ..]
                        if owner == alias =>
                    {
                        map.get(member).cloned().or_else(|| {
                            // Already in target form.
                            map.values()
                                .any(|target| target == member)
                                .then(|| member.clone())
                        })
                    }
                    _ => None,
                };
                if let Some(target) = qualified {
                    let mut type_args: Vec<ast::TypeExpr> = args.drain(2..).collect();
                    for a in &mut type_args {
                        ty(a, alias, map);
                    }
                    *t = if type_args.is_empty() {
                        ast::TypeExpr::Named(target, *span)
                    } else {
                        ast::TypeExpr::Generic(target, type_args, *span)
                    };
                    return;
                }
                for a in args {
                    ty(a, alias, map);
                }
            }
            ast::TypeExpr::Generic(name, args, _) if name == "$dyn" => {
                // Closure23: `dyn alias::Show`.
                if let Some(ast::TypeExpr::Named(trait_name_text, _)) = args.first_mut() {
                    trait_name(trait_name_text, alias, map);
                }
                for a in args.iter_mut().skip(1) {
                    if let ast::TypeExpr::Generic(bname, bargs, _) = a {
                        if bname == "$assoc_bind" && bargs.len() >= 2 {
                            ty(&mut bargs[1], alias, map);
                            continue;
                        }
                    }
                    ty(a, alias, map);
                }
            }
            ast::TypeExpr::Option(inner, _) | ast::TypeExpr::List(inner, _) => {
                ty(inner, alias, map)
            }
            ast::TypeExpr::Result(a, b, _) => {
                ty(a, alias, map);
                ty(b, alias, map);
            }
            ast::TypeExpr::Tuple(ts, _) => {
                for t in ts {
                    ty(t, alias, map);
                }
            }
            ast::TypeExpr::Generic(_, args, _) => {
                for a in args {
                    ty(a, alias, map);
                }
            }
            ast::TypeExpr::Fn(params, ret, _) => {
                for p in params {
                    ty(p, alias, map);
                }
                ty(ret, alias, map);
            }
            ast::TypeExpr::Ref(_, inner, _) => ty(inner, alias, map),
            ast::TypeExpr::Named(_, _) => {}
        }
    }
    for item in items {
        match item {
            ast::Item::Fn(f) => {
                bounds(&mut f.type_params, alias, map);
                for (_, t, _) in &mut f.params {
                    ty(t, alias, map);
                }
                ty(&mut f.ret, alias, map);
                for d in f.defaults.iter_mut().flatten() {
                    expr(d, alias, map);
                }
                for e in &mut f.requires {
                    expr(e, alias, map);
                }
                for e in &mut f.ensures {
                    expr(e, alias, map);
                }
                block(&mut f.body, alias, map);
            }
            ast::Item::Impl(im) => {
                if let Some(trait_name_text) = &mut im.trait_name {
                    trait_name(trait_name_text, alias, map);
                }
                if let Some(member) = im
                    .type_name
                    .strip_prefix(&format!("{alias}::"))
                    .map(|member| member.to_string())
                {
                    if let Some(target) = map.get(&member) {
                        im.type_name = target.clone();
                    }
                }
                for (_, t, _) in &mut im.assoc_types {
                    ty(t, alias, map);
                }
                for (_, t, init, _) in &mut im.companion_statics {
                    ty(t, alias, map);
                    expr(init, alias, map);
                }
                for m in &mut im.methods {
                    bounds(&mut m.type_params, alias, map);
                    for (_, t, _) in &mut m.params {
                        ty(t, alias, map);
                    }
                    ty(&mut m.ret, alias, map);
                    block(&mut m.body, alias, map);
                }
            }
            ast::Item::Class(c) => {
                bounds(&mut c.type_params, alias, map);
                for (implemented, _) in &mut c.implements {
                    trait_name(implemented, alias, map);
                }
                // `extends alias::Parent` -> the loader's
                // renamed `alias$Parent` (closure11).
                if let Some((parent, _)) = &mut c.parent {
                    if let Some(member) = parent
                        .strip_prefix(&format!("{alias}::"))
                        .map(|member| member.to_string())
                    {
                        if let Some(target) = map.get(&member) {
                            *parent = target.clone();
                        }
                    }
                }
                for t in &mut c.parent_args {
                    ty(t, alias, map);
                }
                for inv in &mut c.invariants {
                    expr(inv, alias, map);
                }
                for field in &mut c.fields {
                    ty(&mut field.ty, alias, map);
                    if let Some(d) = &mut field.default {
                        expr(d, alias, map);
                    }
                }
                for method in &mut c.methods {
                    bounds(&mut method.decl.type_params, alias, map);
                    for (_, t, _) in &mut method.decl.params {
                        ty(t, alias, map);
                    }
                    ty(&mut method.decl.ret, alias, map);
                    block(&mut method.decl.body, alias, map);
                }
            }
            ast::Item::Struct(s) => {
                for (_, t, _) in &mut s.fields {
                    ty(t, alias, map);
                }
                for (_, _, t, init, _) in &mut s.special_fields {
                    ty(t, alias, map);
                    expr(init, alias, map);
                }
            }
            ast::Item::Const(c) => {
                // Closure23: a companion static of a
                // qualified type records
                // `$static$alias::Box$field`.
                if let Some(rest) = c.name.strip_prefix("$static$").map(|rest| rest.to_string()) {
                    if let Some((owner, field)) = rest.rsplit_once('$') {
                        let mut owner = owner.to_string();
                        trait_name(&mut owner, alias, map);
                        c.name = format!("$static${owner}${field}");
                    }
                }
                ty(&mut c.ty, alias, map);
                expr(&mut c.value, alias, map);
            }
            ast::Item::Enum(e) => {
                for (_, payload, _) in &mut e.variants {
                    for t in payload {
                        ty(t, alias, map);
                    }
                }
            }
            ast::Item::TypeAlias(a) => {
                ty(&mut a.ty, alias, map);
            }
            ast::Item::Trait(t) => {
                for sup in &mut t.supertraits {
                    trait_name(&mut sup.name, alias, map);
                    for a in &mut sup.args {
                        ty(a, alias, map);
                    }
                    for (_, aty, _) in &mut sup.assoc {
                        ty(aty, alias, map);
                    }
                }
                for (_, default, _) in &mut t.assoc_types {
                    if let Some(d) = default {
                        ty(d, alias, map);
                    }
                }
                for m in &mut t.methods {
                    bounds(&mut m.type_params, alias, map);
                    for (_, mt, _) in &mut m.params {
                        ty(mt, alias, map);
                    }
                    ty(&mut m.ret, alias, map);
                }
            }
            ast::Item::Actor(a) => {
                for (_, t, _) in &mut a.fields {
                    ty(t, alias, map);
                }
                for m in &mut a.methods {
                    bounds(&mut m.type_params, alias, map);
                    for (_, t, _) in &mut m.params {
                        ty(t, alias, map);
                    }
                    ty(&mut m.ret, alias, map);
                    block(&mut m.body, alias, map);
                }
            }
            ast::Item::Macro(m) => {
                expr(&mut m.body, alias, map);
            }
            _ => {}
        }
    }
}

fn cfg_matches(cfg: &str) -> bool {
    let (neg, name) = match cfg.strip_prefix('!') {
        Some(n) => (true, n),
        None => (false, cfg),
    };
    let yes = match name {
        "linux" => cfg!(target_os = "linux"),
        "macos" => cfg!(target_os = "macos"),
        "windows" => cfg!(target_os = "windows"),
        "android" => cfg!(target_os = "android"),
        "ios" => cfg!(target_os = "ios"),
        "unix" => cfg!(unix),
        "debug" => cfg!(debug_assertions),
        "release" => !cfg!(debug_assertions),
        _ => false,
    };
    yes != neg
}

// ---- module loader ----
//
// Closure22 stage 9 (plain-import / loader tails):
// every plain (`import "x";`) or re-export
// (`pub import "x";`) import target gets one global
// *plain assignment* the first time any file
// plain-imports it, in depth-first import order.
// The first copy of a package (or the first file
// providing a declaration) keeps the plain names;
// a later colliding copy — another version/source
// of one package, or a plain file import whose
// declarations duplicate an earlier plain copy's —
// is mangled under a unique prefix instead of
// duplicate-erroring. Each importing file then
// binds its own unqualified references to the first
// plain import in that file providing each name
// (so a transitive importer binds its own version),
// and reaches every plain import qualified as
// `qualifier::name` (the renamed dependency alias,
// the package name, or a file import's directory
// qualifier), macros and contract owners included.
// A re-exported declaration is plainly re-exported:
// an importer with no earlier provider binds the
// plain name to the re-exported copy, and
// `reexporter::name` reaches it otherwise.

#[derive(Clone, PartialEq)]
enum ScannedKind {
    Plain,
    Reexport,
    Alias(String),
    Names(Vec<(String, Option<String>)>),
    /// Closure24: `pub import "x" { foo as bar };`
    ReexportNames(Vec<(String, Option<String>)>),
    /// Closure26: `pub import "x" as alias;`
    ReexportAlias(String),
}

struct ScannedImport {
    rel: String,
    kind: ScannedKind,
    cfg: Option<String>,
}

/// Scan import statements out of a token stream
/// (the loader needs them before parsing, to seed
/// macros/contracts and assign plain copies).
fn scan_imports(toks: &[lexer::Token]) -> Vec<ScannedImport> {
    let ident_at = |i: usize| -> Option<String> {
        match toks.get(i).map(|t| &t.tok) {
            Some(lexer::Tok::Ident(name)) => Some(name.clone()),
            _ => None,
        }
    };
    let mut out = Vec::new();
    let mut i = 0;
    while i < toks.len() {
        let (at, reexport) = if matches!(toks[i].tok, lexer::Tok::Import) {
            (i, false)
        } else if ident_at(i).as_deref() == Some("pub")
            && toks
                .get(i + 1)
                .is_some_and(|t| matches!(t.tok, lexer::Tok::Import))
        {
            (i + 1, true)
        } else {
            i += 1;
            continue;
        };
        let Some(lexer::Tok::Str(rel)) = toks.get(at + 1).map(|t| &t.tok).cloned() else {
            i += 1;
            continue;
        };
        let mut j = at + 2;
        let mut kind = if reexport {
            ScannedKind::Reexport
        } else {
            ScannedKind::Plain
        };
        if ident_at(j).as_deref() == Some("as") {
            if let Some(mut alias) = ident_at(j + 1) {
                j += 2;
                // Closure23: a hyphenated alias
                // (`as core-lib`) scans as one alias.
                while toks
                    .get(j)
                    .is_some_and(|t| matches!(t.tok, lexer::Tok::Minus))
                    && ident_at(j + 1).is_some()
                {
                    alias.push('-');
                    alias.push_str(&ident_at(j + 1).unwrap_or_default());
                    j += 2;
                }
                kind = if reexport {
                    ScannedKind::ReexportAlias(alias)
                } else {
                    ScannedKind::Alias(alias)
                };
            } else {
                j += 2;
            }
        } else if toks
            .get(j)
            .is_some_and(|t| matches!(t.tok, lexer::Tok::LBrace))
        {
            j += 1;
            let mut list = Vec::new();
            // Closure23r2: a names-import original or
            // rename may be hyphenated (`{ foo as my-foo }`).
            let hyphenated_at = |mut at: usize| -> Option<(String, usize)> {
                let mut name = ident_at(at)?;
                at += 1;
                while toks
                    .get(at)
                    .is_some_and(|t| matches!(t.tok, lexer::Tok::Minus))
                    && ident_at(at + 1).is_some()
                {
                    name.push('-');
                    name.push_str(&ident_at(at + 1).unwrap_or_default());
                    at += 2;
                }
                Some((name, at))
            };
            while let Some((name, next)) = hyphenated_at(j) {
                j = next;
                let mut renamed = None;
                if ident_at(j).as_deref() == Some("as") {
                    if let Some((alias, next)) = hyphenated_at(j + 1) {
                        renamed = Some(alias);
                        j = next;
                    } else {
                        j += 1;
                    }
                }
                list.push((name, renamed));
                if toks
                    .get(j)
                    .is_some_and(|t| matches!(t.tok, lexer::Tok::Comma))
                {
                    j += 1;
                    continue;
                }
                break;
            }
            if toks
                .get(j)
                .is_some_and(|t| matches!(t.tok, lexer::Tok::RBrace))
            {
                j += 1;
            }
            kind = if reexport {
                ScannedKind::ReexportNames(list)
            } else {
                ScannedKind::Names(list)
            };
        }
        let mut cfg: Option<String> = None;
        if toks.get(j).is_some_and(|t| matches!(t.tok, lexer::Tok::If)) {
            j += 1;
            let neg = toks
                .get(j)
                .is_some_and(|t| matches!(t.tok, lexer::Tok::Bang));
            if neg {
                j += 1;
            }
            if let Some(name) = ident_at(j) {
                cfg = Some(if neg { format!("!{name}") } else { name });
                j += 1;
            }
        }
        i = j.max(i + 1);
        out.push(ScannedImport { rel, kind, cfg });
    }
    out
}

/// Closure23: the top-level declaration names a file
/// itself declares, scanned from tokens (the loader
/// needs them before parsing, to let an own
/// declaration/macro win the plain name over an
/// imported macro of the same name — the imported
/// macro stays reachable qualified). Exact
/// own-vs-import declaration collisions are detected
/// after the harvest parse, by declaration key.
fn scan_own_decl_names(toks: &[lexer::Token]) -> Vec<String> {
    let mut names = Vec::new();
    let mut depth = 0i32;
    for i in 0..toks.len() {
        match &toks[i].tok {
            lexer::Tok::LBrace => depth += 1,
            lexer::Tok::RBrace => depth -= 1,
            _ if depth == 0 => {
                let is_decl = matches!(
                    toks[i].tok,
                    lexer::Tok::Fn
                        | lexer::Tok::Struct
                        | lexer::Tok::Enum
                        | lexer::Tok::Const
                        | lexer::Tok::Trait
                        | lexer::Tok::Class
                        | lexer::Tok::Type
                        | lexer::Tok::Interface
                ) || matches!(&toks[i].tok, lexer::Tok::Ident(word)
                    if matches!(word.as_str(), "macro" | "actor" | "record" | "union"));
                if is_decl {
                    if let Some(lexer::Tok::Ident(name)) = toks.get(i + 1).map(|t| &t.tok) {
                        if !names.contains(name) {
                            names.push(name.clone());
                        }
                    }
                }
            }
            _ => {}
        }
    }
    names
}

/// Closure23: pick the workspace member declaring
/// `pkg` that an import binds: the one whose version
/// satisfies every declared requirement, refused by
/// name when several do (a path dependency
/// disambiguates). No satisfying member falls back
/// to the first, so the caller's version check
/// reports the mismatch as before.
fn pick_workspace_member(
    ctx: &tools::ProjectContext,
    pkg: &str,
    reqs: &[String],
) -> Result<Option<std::path::PathBuf>, String> {
    let candidates: Vec<std::path::PathBuf> = ctx
        .locals()
        .into_iter()
        .filter(|(name, _)| name == pkg)
        .map(|(_, dir)| dir)
        .collect();
    if candidates.len() <= 1 {
        return Ok(candidates.into_iter().next());
    }
    let satisfying: Vec<std::path::PathBuf> = candidates
        .iter()
        .filter(|dir| {
            tools::read_manifest(dir).is_ok_and(|manifest| {
                reqs.iter().all(|req| {
                    tools::requirement_dist_tag(req).is_some()
                        || tools::requirement_matches(req, &manifest.version)
                })
            })
        })
        .cloned()
        .collect();
    match satisfying.len() {
        1 => Ok(satisfying.into_iter().next()),
        0 => Ok(candidates.into_iter().next()),
        _ => Err(format!(
            "package `{pkg}` is declared by {} workspace members satisfying \
             requirement ({}) ({}); declare a path dependency naming the intended member",
            satisfying.len(),
            if reqs.is_empty() {
                "none declared".to_string()
            } else {
                reqs.join(", ")
            },
            satisfying
                .iter()
                .map(|dir| dir.display().to_string())
                .collect::<Vec<_>>()
                .join(", ")
        )),
    }
}

fn sanitize_ident(name: &str) -> String {
    let mut out: String = name
        .chars()
        .map(|c| {
            if c.is_ascii_alphanumeric() || c == '_' {
                c
            } else {
                '_'
            }
        })
        .collect();
    if out.is_empty() {
        out = "import".to_string();
    }
    if out.chars().next().is_some_and(|c| c.is_ascii_digit()) {
        out = format!("_{out}");
    }
    out
}

/// What one import statement resolves to, before the
/// plain/rich decision: the canonical entry file,
/// its collision group (the real package name for
/// `pkg:` imports; the entry itself for file
/// imports, whose collisions are declaration-based),
/// and the qualifier an importer reaches it by.
struct ImportIdentity {
    entry: std::path::PathBuf,
    display: String,
    group: String,
    qualifier: String,
    /// Closure23: the qualifier as written, when it
    /// differs from the sanitized form (a hyphenated
    /// package name or directory: `core-lib` for
    /// `core_lib`). Both forms reach the import.
    qualifier_raw: String,
    /// The qualifier is written by the importer (a
    /// package alias/name), so it stays the exposed
    /// qualifier even when the mangled prefix had to
    /// be disambiguated. A file import's derived
    /// qualifier instead follows the final prefix.
    qualifier_authored: bool,
    hidden_prefix: String,
    version: Option<String>,
}

/// The declarations, macros and contract seed one
/// entry exposes to a plain importer, with final
/// (possibly mangled) target names. `decls` is the
/// entry's own declarations plus its `pub import`
/// re-exports; `decls_all` also carries transitive
/// plain-import declarations (for rich alias/names
/// imports, whose rename covers the whole subtree).
/// Macro bodies already reference final declaration
/// names; sibling-macro invocations keep the plain
/// macro name and are qualified by the importer
/// when it seeds the qualified form.
#[derive(Clone, Default)]
struct ExportInfo {
    decls: Vec<(String, String)>,
    decls_all: Vec<(String, String)>,
    /// Closure23: the entry's own declaration names,
    /// so a rich import can tell an own declaration
    /// from a same-name inner plain import it
    /// collides with (the inner copy mangles and
    /// keeps its mangled name under the rich rename).
    own_decls: Vec<String>,
    /// Closure23r2: original names that are free
    /// functions (own plus re-exported), so a pinned
    /// overload target is only ever a function.
    fn_decls: Vec<String>,
    /// Closure24: every free-function provider this
    /// entry makes plainly visible, as (visible name,
    /// final declaration name): own, transitive plain
    /// imports and renamed re-exports, duplicates by
    /// visible name kept (an overload set may span
    /// files). A plain reference in a file resolves
    /// among exactly the providers visible there.
    fn_providers: Vec<(String, String, String)>,
    /// Closure24: declaration collision keys of this
    /// entry's own plus renamed re-exported
    /// declarations, under their exported names.
    decl_keys: Vec<String>,
    macros_plain: Vec<parser::MacroDecl>,
    macros_reexport: Vec<parser::MacroDecl>,
    seed: parser::ContractSeed,
    /// Closure26: alias re-exports this entry
    /// exposes to its importers: (qualifier,
    /// original -> final `alias$original` target,
    /// macros with bodies already renamed to those
    /// targets, seeded by importers as
    /// `qualifier::name`).
    alias_reexports: Vec<(String, Vec<(String, String)>, Vec<parser::MacroDecl>)>,
}

impl ExportInfo {
    /// Closure23: does `original` name an own
    /// declaration whose target differs from the
    /// `decls_all` target (an inner plain import
    /// colliding with the own declaration)?
    fn own_collides(&self, original: &str, target: &str) -> bool {
        self.own_decls.iter().any(|decl| decl == original)
            && self
                .decls
                .iter()
                .find(|(name, _)| name == original)
                .is_some_and(|(_, own_target)| own_target != target)
    }
}

#[derive(Clone)]
struct PlainAssignment {
    group: String,
    /// `None` for the plain copy; the unique mangle
    /// prefix for a colliding later copy.
    prefix: Option<String>,
    /// Closure23r2: for a plain copy whose function
    /// overloads are pinned (a qualified reference must
    /// reach this file's overload alone), the unique
    /// pin suffix: the declaration is renamed
    /// `name$pin$<pin_prefix>` and the checker keeps it
    /// in the plain overload set under `name`.
    pin_prefix: Option<String>,
    export: ExportInfo,
}

/// One file's own declarations/macros/contract seed
/// as written, harvested once. Assignment-independent:
/// the seed is the file's own only, macro bodies are
/// as written.
struct RawFile {
    decls: Vec<String>,
    /// Closure23r2: own free-function names.
    fn_decls: Vec<String>,
    decl_keys: Vec<String>,
    macros: Vec<parser::MacroDecl>,
    seed: parser::ContractSeed,
    imports: Vec<ScannedImport>,
}

/// What one file's imports give its parse and its
/// own items: the contract seed and macro seed to
/// parse with, the ordered plain-binding renames
/// for its own references, and the qualified
/// `alias::name` maps.
struct FileBindings {
    seed: parser::ContractSeed,
    macros: Vec<parser::MacroDecl>,
    /// (rename map, declaration names this import
    /// provides) per plain/re-export/names import,
    /// in source order. A rename entry applies only
    /// when no earlier import (or the file itself)
    /// already provides that name.
    plain_imports: Vec<(RenameMap, Vec<String>)>,
    alias_maps: Vec<(String, RenameMap)>,
    /// Closure24: free-function providers this file's
    /// imports make plainly visible, (visible name,
    /// final declaration name), in import order.
    fn_providers: Vec<(String, String, String)>,
    /// Closure28-c: a cfg-matching import of this
    /// file does not resolve on disk (formatter
    /// tolerance for its macros/reflection types).
    unresolved_import: bool,
    /// Closure28-c: plain macro names exported by
    /// two different plain imports of this file;
    /// invoking one plainly is ambiguous.
    ambiguous_macros: Vec<String>,
}

/// Span-free type key for overload-collision
/// detection between plain file imports.
fn type_key(t: &ast::TypeExpr) -> String {
    match t {
        ast::TypeExpr::Named(name, _) => name.clone(),
        ast::TypeExpr::Option(inner, _) => format!("Option<{}>", type_key(inner)),
        ast::TypeExpr::List(inner, _) => format!("List<{}>", type_key(inner)),
        ast::TypeExpr::Result(a, b, _) => {
            format!("Result<{},{}>", type_key(a), type_key(b))
        }
        ast::TypeExpr::Tuple(ts, _) => format!(
            "({})",
            ts.iter().map(type_key).collect::<Vec<_>>().join(",")
        ),
        ast::TypeExpr::Generic(name, args, _) => format!(
            "{name}<{}>",
            args.iter().map(type_key).collect::<Vec<_>>().join(",")
        ),
        ast::TypeExpr::Fn(params, ret, _) => format!(
            "fn({})->{}",
            params.iter().map(type_key).collect::<Vec<_>>().join(","),
            type_key(ret)
        ),
        ast::TypeExpr::Ref(mutable, inner, _) => {
            format!("&{}{}", if *mutable { "mut " } else { "" }, type_key(inner))
        }
    }
}

/// Declaration collision keys for one file's items:
/// two plain copies collide when a key repeats
/// across entries. Overloaded free functions with
/// different parameter types do not collide (they
/// are one overload set, as the checker allows);
/// every other top-level name is one declaration.
fn decl_keys(items: &[ast::Item], macros: &[parser::MacroDecl]) -> Vec<String> {
    let mut keys = Vec::new();
    let fn_key = |owner: Option<&str>, f: &ast::FnDecl| -> Option<String> {
        if f.name.starts_with('$') {
            return None;
        }
        let params: Vec<String> = f.params.iter().map(|(_, t, _)| type_key(t)).collect();
        Some(match owner {
            Some(owner) => format!("impl:{owner}::{}({})", f.name, params.join(",")),
            None if f.type_params.is_empty() => {
                format!("fn:{}({})", f.name, params.join(","))
            }
            None => format!("decl:{}", f.name),
        })
    };
    for item in items {
        match item {
            ast::Item::Fn(f) => keys.extend(fn_key(None, f)),
            ast::Item::Struct(s) if !s.name.starts_with('$') => {
                keys.push(format!("decl:{}", s.name))
            }
            ast::Item::Enum(e) if !e.name.starts_with('$') => keys.push(format!("decl:{}", e.name)),
            ast::Item::Const(c) if !c.name.starts_with('$') => {
                keys.push(format!("decl:{}", c.name))
            }
            ast::Item::Trait(t) => keys.push(format!("decl:{}", t.name)),
            ast::Item::TypeAlias(a) => keys.push(format!("decl:{}", a.name)),
            ast::Item::Class(c) => keys.push(format!("decl:{}", c.name)),
            ast::Item::Actor(a) => keys.push(format!("decl:{}", a.name)),
            ast::Item::Impl(im) => {
                let owner = match &im.trait_name {
                    Some(trait_name) => {
                        format!("{trait_name} for {}", im.type_name)
                    }
                    None => im.type_name.clone(),
                };
                for m in &im.methods {
                    keys.extend(fn_key(Some(&owner), m));
                }
            }
            _ => {}
        }
    }
    for m in macros {
        keys.push(format!("macro:{}", m.name));
    }
    keys
}

/// Closure24: deterministic hidden declaration name
/// for a copy whose exported name may collide with
/// another copy's (`$scope$<hash>$<name>`). The hash
/// is of the owning entry path and the exported
/// name, so the loader, macro seeding and export
/// computation all derive the same name without
/// predicting load order.
fn hidden_decl_name(owner: &std::path::Path, name: &str) -> String {
    use std::hash::{Hash, Hasher};
    let mut hasher = std::collections::hash_map::DefaultHasher::new();
    owner.hash(&mut hasher);
    name.hash(&mut hasher);
    format!("$scope${:016x}${name}", hasher.finish())
}

/// Closure24: deterministic hidden name for an
/// unselected declaration of a names/pub-names
/// copy. Macro bodies and contract clauses that
/// reference an unselected declaration of their
/// defining file bind this name, and the copy
/// loads the declaration under it, so the
/// reference resolves however the macro/contract
/// was imported. The selection is part of the
/// identity: two names imports of one file with
/// different selections are different copies.
fn hidden_names_copy_decl_name(
    importer: &std::path::Path,
    inner: &std::path::Path,
    names: &[(String, Option<String>)],
    name: &str,
) -> String {
    use std::hash::{Hash, Hasher};
    let mut hasher = std::collections::hash_map::DefaultHasher::new();
    importer.hash(&mut hasher);
    inner.hash(&mut hasher);
    let mut selection: Vec<String> = names
        .iter()
        .map(|(name, renamed)| format!("{name}={}", renamed.as_deref().unwrap_or(name)))
        .collect();
    selection.sort();
    selection.hash(&mut hasher);
    name.hash(&mut hasher);
    format!("$scope${:016x}${name}", hasher.finish())
}

/// Closure24: the base name of a hidden declaration
/// name (`$scope$<hash>$bar` -> `bar`), if it is one.
fn hidden_decl_base(name: &str) -> Option<&str> {
    let rest = name.strip_prefix("$scope$")?;
    let (hash, base) = rest.split_once('$')?;
    if hash.len() == 16 && hash.chars().all(|c| c.is_ascii_hexdigit()) {
        Some(base)
    } else {
        None
    }
}

/// Closure24: encode a plain-reference overload set
/// visible in one file as a synthetic reference name
/// (`pick$scope$pick%24pin%a+pick%24pin%b`): the
/// written name, then the final declaration names
/// of exactly the providers visible in that file,
/// percent-escaped and `+`-joined. The checker
/// expands it to those declarations alone, so a
/// plain reference never resolves through providers
/// its file cannot see. Encoding the set in the
/// name (rather than a side table) keeps it correct
/// through macro expansion, contract seeding and
/// copy renaming, which all rewrite the name.
fn scope_set_name(name: &str, targets: &[String]) -> String {
    let encoded: Vec<String> = targets
        .iter()
        .map(|target| {
            target
                .replace('%', "%25")
                .replace('$', "%24")
                .replace('+', "%2B")
        })
        .collect();
    format!("{name}$scope${}", encoded.join("+"))
}

/// Decode a scope-set reference name into its
/// written name and provider declaration names.
fn scope_set_parts(name: &str) -> Option<(&str, Vec<String>)> {
    if name.starts_with('$') {
        return None;
    }
    let (base, encoded) = name.split_once("$scope$")?;
    if base.is_empty() || encoded.is_empty() {
        return None;
    }
    let mut targets = Vec::new();
    for part in encoded.split('+') {
        let mut target = String::new();
        let mut chars = part.chars();
        while let Some(c) = chars.next() {
            if c == '%' {
                let hex: String = chars.by_ref().take(2).collect();
                match hex.as_str() {
                    "24" => target.push('$'),
                    "25" => target.push('%'),
                    "2B" => target.push('+'),
                    _ => return None,
                }
            } else {
                target.push(c);
            }
        }
        targets.push(target);
    }
    Some((base, targets))
}

/// Closure24: a declaration collision key under a
/// renamed re-export (`fn:foo(Int)` -> `fn:bar(Int)`,
/// `decl:Box` -> `decl:Crate`, `macro:twice` ->
/// `macro:dbl`, `impl:Box::m(Int)` ->
/// `impl:Crate::m(Int)`).
fn renamed_decl_key(key: &str, name: &str, renamed: &str) -> Option<String> {
    if let Some(rest) = key.strip_prefix(&format!("fn:{name}(")) {
        return Some(format!("fn:{renamed}({rest}"));
    }
    if key == format!("decl:{name}") {
        return Some(format!("decl:{renamed}"));
    }
    if key == format!("macro:{name}") {
        return Some(format!("macro:{renamed}"));
    }
    if let Some(rest) = key.strip_prefix(&format!("impl:{name}::")) {
        return Some(format!("impl:{renamed}::{rest}"));
    }
    if let Some(rest) = key.strip_prefix("impl:") {
        if let Some((owner, tail)) = rest.split_once("::") {
            if let Some((trait_name, type_name)) = owner.split_once(" for ") {
                if type_name == name {
                    return Some(format!("impl:{trait_name} for {renamed}::{tail}"));
                }
            }
        }
    }
    None
}

/// Closure24: visit every plain free-function
/// reference name in an expression, bound-aware:
/// `Name` and `GenericCall` names that are not
/// local bindings, macro markers or synthetic
/// names. The callback may rewrite the name in
/// place (plain-scope pinning) or record it
/// (pin discovery). Method names, qualified paths,
/// struct-literal and type names are not plain
/// function references and are not visited.
fn visit_plain_refs_expr(
    e: &mut ast::Expr,
    bound: &mut Vec<String>,
    visit: &mut dyn FnMut(&mut String),
) {
    match &mut e.kind {
        ast::ExprKind::Name(name) => {
            if !bound.iter().any(|b| b == name) && !name.starts_with('$') {
                visit(name);
            }
        }
        ast::ExprKind::GenericCall(name, _, args) => {
            if !bound.iter().any(|b| b == name) && !name.starts_with('$') {
                visit(name);
            }
            for arg in args {
                visit_plain_refs_expr(arg, bound, visit);
            }
        }
        ast::ExprKind::Call(callee, args) => {
            visit_plain_refs_expr(callee, bound, visit);
            for arg in args {
                visit_plain_refs_expr(arg, bound, visit);
            }
        }
        ast::ExprKind::Unary(_, inner)
        | ast::ExprKind::Try(inner)
        | ast::ExprKind::Await(inner)
        | ast::ExprKind::Yield(inner)
        | ast::ExprKind::YieldFrom(inner)
        | ast::ExprKind::Spread(inner)
        | ast::ExprKind::DeferExpr(inner)
        | ast::ExprKind::Field(inner, _) => visit_plain_refs_expr(inner, bound, visit),
        ast::ExprKind::Binary(_, a, b)
        | ast::ExprKind::Index(a, b)
        | ast::ExprKind::Coalesce(a, b)
        | ast::ExprKind::Pipeline(a, b) => {
            visit_plain_refs_expr(a, bound, visit);
            visit_plain_refs_expr(b, bound, visit);
        }
        ast::ExprKind::StructLit(_, fields) => {
            for (_, value, _) in fields {
                visit_plain_refs_expr(value, bound, visit);
            }
        }
        ast::ExprKind::ListLit(items)
        | ast::ExprKind::TupleLit(items)
        | ast::ExprKind::SpreadList(items) => {
            for item in items {
                visit_plain_refs_expr(item, bound, visit);
            }
        }
        ast::ExprKind::Lambda { params, body, .. }
        | ast::ExprKind::AsyncLambda { params, body, .. } => {
            let saved = bound.len();
            bound.extend(params.iter().map(|(name, _, _)| name.clone()));
            visit_plain_refs_expr(body, bound, visit);
            bound.truncate(saved);
        }
        ast::ExprKind::If(cond, then, els) => {
            visit_plain_refs_expr(cond, bound, visit);
            visit_plain_refs_block(then, bound, visit);
            visit_plain_refs_block(els, bound, visit);
        }
        ast::ExprKind::Match(scrut, arms) | ast::ExprKind::When(scrut, arms) => {
            visit_plain_refs_expr(scrut, bound, visit);
            for arm in arms {
                let saved = bound.len();
                let mut binds = Vec::new();
                pattern_bindings(&arm.pattern, &mut binds);
                bound.extend(binds);
                if let Some(guard) = &mut arm.guard {
                    visit_plain_refs_expr(guard, bound, visit);
                }
                match &mut arm.body {
                    ast::ArmBody::Expr(body) => visit_plain_refs_expr(body, bound, visit),
                    ast::ArmBody::Block(block) => visit_plain_refs_block(block, bound, visit),
                }
                bound.truncate(saved);
            }
        }
        ast::ExprKind::Block(block) | ast::ExprKind::Defer(block) => {
            visit_plain_refs_block(block, bound, visit)
        }
        ast::ExprKind::Guard { cond, els } => {
            visit_plain_refs_expr(cond, bound, visit);
            visit_plain_refs_block(els, bound, visit);
        }
        ast::ExprKind::Select(arms) => {
            for arm in arms {
                match &mut arm.kind {
                    ast::SelectArmKind::Recv { channel, .. } => {
                        visit_plain_refs_expr(channel, bound, visit)
                    }
                    ast::SelectArmKind::Send { channel, value, .. } => {
                        visit_plain_refs_expr(channel, bound, visit);
                        visit_plain_refs_expr(value, bound, visit);
                    }
                    ast::SelectArmKind::Timeout(timeout) => {
                        visit_plain_refs_expr(timeout, bound, visit)
                    }
                    ast::SelectArmKind::Default => {}
                }
                visit_plain_refs_block(&mut arm.body, bound, visit);
            }
        }
        ast::ExprKind::MacroCall(_, args) => {
            for arg in args {
                visit_plain_refs_expr(arg, bound, visit);
            }
        }
        ast::ExprKind::NamedArg(_, value) => visit_plain_refs_expr(value, bound, visit),
        ast::ExprKind::SafeNav(recv, _, args) => {
            visit_plain_refs_expr(recv, bound, visit);
            if let Some(args) = args {
                for arg in args {
                    visit_plain_refs_expr(arg, bound, visit);
                }
            }
        }
        ast::ExprKind::IfLet(segs, then, els) => {
            let saved = bound.len();
            for seg in segs {
                match seg {
                    ast::LetChainSeg::Pattern(pattern, scrut, _) => {
                        visit_plain_refs_expr(scrut, bound, visit);
                        let mut binds = Vec::new();
                        pattern_bindings(pattern, &mut binds);
                        bound.extend(binds);
                    }
                    ast::LetChainSeg::Cond(cond) => visit_plain_refs_expr(cond, bound, visit),
                }
            }
            visit_plain_refs_block(then, bound, visit);
            visit_plain_refs_block(els, bound, visit);
            bound.truncate(saved);
        }
        ast::ExprKind::Interp(segs) => {
            for seg in segs {
                if let ast::InterpSeg::Expr(inner) = seg {
                    visit_plain_refs_expr(inner, bound, visit);
                }
            }
        }
        _ => {}
    }
}

fn visit_plain_refs_block(
    block: &mut ast::Block,
    bound: &mut Vec<String>,
    visit: &mut dyn FnMut(&mut String),
) {
    let saved = bound.len();
    for stmt in &mut block.stmts {
        visit_plain_refs_stmt(stmt, bound, visit);
    }
    if let Some(tail) = &mut block.tail {
        visit_plain_refs_expr(tail, bound, visit);
    }
    bound.truncate(saved);
}

fn visit_plain_refs_stmt(
    stmt: &mut ast::Stmt,
    bound: &mut Vec<String>,
    visit: &mut dyn FnMut(&mut String),
) {
    match stmt {
        ast::Stmt::Let { name, value, .. } => {
            visit_plain_refs_expr(value, bound, visit);
            bound.push(name.clone());
        }
        ast::Stmt::LetTuple { names, value, .. } => {
            visit_plain_refs_expr(value, bound, visit);
            bound.extend(names.iter().cloned());
        }
        ast::Stmt::Assign { place, value, .. } => {
            visit_plain_refs_expr(place, bound, visit);
            visit_plain_refs_expr(value, bound, visit);
        }
        ast::Stmt::Return(Some(value), _) | ast::Stmt::Expr(value) => {
            visit_plain_refs_expr(value, bound, visit)
        }
        ast::Stmt::If {
            cond, then, els, ..
        } => {
            visit_plain_refs_expr(cond, bound, visit);
            visit_plain_refs_block(then, bound, visit);
            if let Some(els) = els {
                match &mut **els {
                    ast::StmtOrBlock::Block(block) => visit_plain_refs_block(block, bound, visit),
                    ast::StmtOrBlock::If(inner) => visit_plain_refs_stmt(inner, bound, visit),
                }
            }
        }
        ast::Stmt::While {
            cond,
            body,
            invariants,
            variant,
            ..
        } => {
            visit_plain_refs_expr(cond, bound, visit);
            for invariant in invariants {
                visit_plain_refs_expr(invariant, bound, visit);
            }
            if let Some(variant) = variant {
                visit_plain_refs_expr(variant, bound, visit);
            }
            visit_plain_refs_block(body, bound, visit);
        }
        ast::Stmt::For {
            name,
            from,
            to,
            body,
            invariants,
            variant,
            ..
        } => {
            visit_plain_refs_expr(from, bound, visit);
            visit_plain_refs_expr(to, bound, visit);
            for invariant in invariants {
                visit_plain_refs_expr(invariant, bound, visit);
            }
            if let Some(variant) = variant {
                visit_plain_refs_expr(variant, bound, visit);
            }
            bound.push(name.clone());
            visit_plain_refs_block(body, bound, visit);
            bound.pop();
        }
        ast::Stmt::ForEach {
            name,
            pattern,
            iter,
            body,
            invariants,
            variant,
            ..
        } => {
            visit_plain_refs_expr(iter, bound, visit);
            for invariant in invariants {
                visit_plain_refs_expr(invariant, bound, visit);
            }
            if let Some(variant) = variant {
                visit_plain_refs_expr(variant, bound, visit);
            }
            let saved = bound.len();
            match pattern {
                Some(pat) => bound.extend(pat.binding_names()),
                None => bound.push(name.clone()),
            }
            visit_plain_refs_block(body, bound, visit);
            bound.truncate(saved);
        }
        ast::Stmt::GuardLet {
            name, value, els, ..
        } => {
            visit_plain_refs_expr(value, bound, visit);
            visit_plain_refs_block(els, bound, visit);
            bound.push(name.clone());
        }
        ast::Stmt::IfLet {
            segs, then, els, ..
        } => {
            let saved = bound.len();
            for seg in segs {
                match seg {
                    ast::LetChainSeg::Pattern(pattern, scrut, _) => {
                        visit_plain_refs_expr(scrut, bound, visit);
                        let mut binds = Vec::new();
                        pattern_bindings(pattern, &mut binds);
                        bound.extend(binds);
                    }
                    ast::LetChainSeg::Cond(cond) => visit_plain_refs_expr(cond, bound, visit),
                }
            }
            visit_plain_refs_block(then, bound, visit);
            if let Some(els) = els {
                match &mut **els {
                    ast::StmtOrBlock::Block(block) => visit_plain_refs_block(block, bound, visit),
                    ast::StmtOrBlock::If(inner) => visit_plain_refs_stmt(inner, bound, visit),
                }
            }
            bound.truncate(saved);
        }
        ast::Stmt::WhileLet { segs, body, .. } => {
            let saved = bound.len();
            for seg in segs {
                match seg {
                    ast::LetChainSeg::Pattern(pattern, scrut, _) => {
                        visit_plain_refs_expr(scrut, bound, visit);
                        let mut binds = Vec::new();
                        pattern_bindings(pattern, &mut binds);
                        bound.extend(binds);
                    }
                    ast::LetChainSeg::Cond(cond) => visit_plain_refs_expr(cond, bound, visit),
                }
            }
            visit_plain_refs_block(body, bound, visit);
            bound.truncate(saved);
        }
        ast::Stmt::LetPattern {
            pattern,
            value,
            els,
            ..
        } => {
            visit_plain_refs_expr(value, bound, visit);
            if let Some(els) = els {
                visit_plain_refs_block(els, bound, visit);
            }
            let mut binds = Vec::new();
            pattern_bindings(pattern, &mut binds);
            bound.extend(binds);
        }
        ast::Stmt::LocalFn(decl) => {
            visit_plain_refs_fn(decl, visit);
            bound.push(decl.name.clone());
        }
        _ => {}
    }
}

fn visit_plain_refs_fn(decl: &mut ast::FnDecl, visit: &mut dyn FnMut(&mut String)) {
    let mut bound: Vec<String> = decl
        .params
        .iter()
        .map(|(name, _, _)| name.clone())
        .collect();
    bound.push("self".to_string());
    bound.push("result".to_string());
    for default in decl.defaults.iter_mut().flatten() {
        visit_plain_refs_expr(default, &mut bound, visit);
    }
    for clause in decl.requires.iter_mut().chain(decl.ensures.iter_mut()) {
        visit_plain_refs_expr(clause, &mut bound, visit);
    }
    visit_plain_refs_block(&mut decl.body, &mut bound, visit);
}

/// Visit plain references in one item's bodies,
/// defaults, contract clauses and initializers
/// (never its declaration name or type positions).
fn visit_plain_refs_item(item: &mut ast::Item, visit: &mut dyn FnMut(&mut String)) {
    match item {
        ast::Item::Fn(decl) => visit_plain_refs_fn(decl, visit),
        ast::Item::Const(decl) => visit_plain_refs_expr(&mut decl.value, &mut Vec::new(), visit),
        ast::Item::Impl(decl) => {
            for (_, _, init, _) in &mut decl.companion_statics {
                visit_plain_refs_expr(init, &mut Vec::new(), visit);
            }
            for method in &mut decl.methods {
                visit_plain_refs_fn(method, visit);
            }
        }
        ast::Item::Class(decl) => {
            for field in &mut decl.fields {
                if let Some(default) = &mut field.default {
                    visit_plain_refs_expr(default, &mut Vec::new(), visit);
                }
            }
            for invariant in &mut decl.invariants {
                let mut bound = vec!["self".to_string()];
                visit_plain_refs_expr(invariant, &mut bound, visit);
            }
            for method in &mut decl.methods {
                visit_plain_refs_fn(&mut method.decl, visit);
            }
        }
        ast::Item::Struct(decl) => {
            for (_, _, _, init, _) in &mut decl.special_fields {
                visit_plain_refs_expr(init, &mut Vec::new(), visit);
            }
        }
        ast::Item::Trait(decl) => {
            for method in &mut decl.methods {
                let mut bound: Vec<String> = method
                    .params
                    .iter()
                    .map(|(name, _, _)| name.clone())
                    .collect();
                bound.push("self".to_string());
                bound.push("result".to_string());
                for clause in method.requires.iter_mut().chain(method.ensures.iter_mut()) {
                    visit_plain_refs_expr(clause, &mut bound, visit);
                }
            }
        }
        ast::Item::Actor(decl) => {
            for method in &mut decl.methods {
                visit_plain_refs_fn(method, visit);
            }
        }
        ast::Item::Macro(decl) => {
            let mut bound = decl.params.clone();
            visit_plain_refs_expr(&mut decl.body, &mut bound, visit);
        }
        _ => {}
    }
}

/// Closure24: the plain-scope rewrite for one
/// written name from its visible providers: a
/// single provider's final declaration name, or a
/// scope-set name encoding several providers.
/// `None` when the single provider already carries
/// the written name (a later copy rename makes it
/// unique) or there is no provider.
/// Closure24: deterministic hidden name for a macro
/// invocation bound in its defining file. A macro
/// body invoking a sibling/imported macro rewrites
/// the invocation to this name and carries the
/// target as a hidden sibling, so the expansion
/// resolves in the defining scope however the
/// outer macro was imported (plain, qualified,
/// alias, names-only, renamed re-export).
fn hidden_macro_name(entry: &std::path::Path, invocation: &str) -> String {
    use std::hash::{Hash, Hasher};
    let mut hasher = std::collections::hash_map::DefaultHasher::new();
    entry.hash(&mut hasher);
    invocation.hash(&mut hasher);
    format!(
        "$scope${:016x}${}",
        hasher.finish(),
        invocation.replace("::", "$")
    )
}

/// Closure24: rewrite qualified references in one
/// expression (a macro body or contract clause)
/// through one import's alias map.
fn rewrite_alias_expr(e: &mut ast::Expr, alias: &str, map: &RenameMap) {
    let span = e.span;
    let mut items = vec![ast::Item::Const(ast::ConstDecl {
        name: "$scope$rewrite".to_string(),
        span,
        ty: ast::TypeExpr::Named("Int".to_string(), span),
        value: e.clone(),
        annotations: Vec::new(),
    })];
    rewrite_alias_refs(&mut items, alias, map);
    if let ast::Item::Const(decl) = items.into_iter().next().unwrap() {
        *e = decl.value;
    }
}

/// Closure24: collect hidden macro invocation names
/// (`$macro$$scope$...`) in an expression.
fn collect_macro_invocations(e: &ast::Expr, out: &mut Vec<String>) {
    if let ast::ExprKind::Call(callee, _) = &e.kind {
        if let ast::ExprKind::Name(name) = &callee.kind {
            if let Some(invocation) = name.strip_prefix("$macro$") {
                if invocation.starts_with("$scope$") && !out.contains(&invocation.to_string()) {
                    out.push(invocation.to_string());
                }
            }
        }
    }
    match &e.kind {
        ast::ExprKind::Call(callee, args) => {
            collect_macro_invocations(callee, out);
            for arg in args {
                collect_macro_invocations(arg, out);
            }
        }
        ast::ExprKind::GenericCall(_, _, args) => {
            for arg in args {
                collect_macro_invocations(arg, out);
            }
        }
        ast::ExprKind::Unary(_, inner)
        | ast::ExprKind::Try(inner)
        | ast::ExprKind::Await(inner)
        | ast::ExprKind::Yield(inner)
        | ast::ExprKind::YieldFrom(inner)
        | ast::ExprKind::Spread(inner)
        | ast::ExprKind::DeferExpr(inner)
        | ast::ExprKind::Field(inner, _) => collect_macro_invocations(inner, out),
        ast::ExprKind::Binary(_, a, b)
        | ast::ExprKind::Index(a, b)
        | ast::ExprKind::Coalesce(a, b)
        | ast::ExprKind::Pipeline(a, b) => {
            collect_macro_invocations(a, out);
            collect_macro_invocations(b, out);
        }
        ast::ExprKind::StructLit(_, fields) => {
            for (_, value, _) in fields {
                collect_macro_invocations(value, out);
            }
        }
        ast::ExprKind::ListLit(items)
        | ast::ExprKind::TupleLit(items)
        | ast::ExprKind::SpreadList(items) => {
            for item in items {
                collect_macro_invocations(item, out);
            }
        }
        ast::ExprKind::Lambda { body, .. } | ast::ExprKind::AsyncLambda { body, .. } => {
            collect_macro_invocations(body, out)
        }
        ast::ExprKind::If(cond, then, els) => {
            collect_macro_invocations(cond, out);
            collect_macro_invocations_block(then, out);
            collect_macro_invocations_block(els, out);
        }
        ast::ExprKind::Match(scrut, arms) | ast::ExprKind::When(scrut, arms) => {
            collect_macro_invocations(scrut, out);
            for arm in arms {
                if let Some(guard) = &arm.guard {
                    collect_macro_invocations(guard, out);
                }
                match &arm.body {
                    ast::ArmBody::Expr(body) => collect_macro_invocations(body, out),
                    ast::ArmBody::Block(block) => collect_macro_invocations_block(block, out),
                }
            }
        }
        ast::ExprKind::Block(block) | ast::ExprKind::Defer(block) => {
            collect_macro_invocations_block(block, out)
        }
        ast::ExprKind::Guard { cond, els } => {
            collect_macro_invocations(cond, out);
            collect_macro_invocations_block(els, out);
        }
        ast::ExprKind::Select(arms) => {
            for arm in arms {
                match &arm.kind {
                    ast::SelectArmKind::Recv { channel, .. } => {
                        collect_macro_invocations(channel, out)
                    }
                    ast::SelectArmKind::Send { channel, value, .. } => {
                        collect_macro_invocations(channel, out);
                        collect_macro_invocations(value, out);
                    }
                    ast::SelectArmKind::Timeout(timeout) => collect_macro_invocations(timeout, out),
                    ast::SelectArmKind::Default => {}
                }
                collect_macro_invocations_block(&arm.body, out);
            }
        }
        ast::ExprKind::MacroCall(_, args) => {
            for arg in args {
                collect_macro_invocations(arg, out);
            }
        }
        ast::ExprKind::NamedArg(_, value) => collect_macro_invocations(value, out),
        ast::ExprKind::SafeNav(recv, _, args) => {
            collect_macro_invocations(recv, out);
            if let Some(args) = args {
                for arg in args {
                    collect_macro_invocations(arg, out);
                }
            }
        }
        ast::ExprKind::IfLet(segs, then, els) => {
            for seg in segs {
                match seg {
                    ast::LetChainSeg::Pattern(_, scrut, _) => collect_macro_invocations(scrut, out),
                    ast::LetChainSeg::Cond(cond) => collect_macro_invocations(cond, out),
                }
            }
            collect_macro_invocations_block(then, out);
            collect_macro_invocations_block(els, out);
        }
        ast::ExprKind::Interp(segs) => {
            for seg in segs {
                if let ast::InterpSeg::Expr(inner) = seg {
                    collect_macro_invocations(inner, out);
                }
            }
        }
        _ => {}
    }
}

fn collect_macro_invocations_block(block: &ast::Block, out: &mut Vec<String>) {
    for stmt in &block.stmts {
        collect_macro_invocations_stmt(stmt, out);
    }
    if let Some(tail) = &block.tail {
        collect_macro_invocations(tail, out);
    }
}

fn collect_macro_invocations_stmt(stmt: &ast::Stmt, out: &mut Vec<String>) {
    match stmt {
        ast::Stmt::Let { value, .. }
        | ast::Stmt::LetTuple { value, .. }
        | ast::Stmt::Return(Some(value), _)
        | ast::Stmt::Expr(value) => collect_macro_invocations(value, out),
        ast::Stmt::Assign { place, value, .. } => {
            collect_macro_invocations(place, out);
            collect_macro_invocations(value, out);
        }
        ast::Stmt::If {
            cond, then, els, ..
        } => {
            collect_macro_invocations(cond, out);
            collect_macro_invocations_block(then, out);
            if let Some(els) = els {
                match &**els {
                    ast::StmtOrBlock::Block(block) => collect_macro_invocations_block(block, out),
                    ast::StmtOrBlock::If(inner) => collect_macro_invocations_stmt(inner, out),
                }
            }
        }
        ast::Stmt::While { cond, body, .. } => {
            collect_macro_invocations(cond, out);
            collect_macro_invocations_block(body, out);
        }
        ast::Stmt::For { from, to, body, .. } => {
            collect_macro_invocations(from, out);
            collect_macro_invocations(to, out);
            collect_macro_invocations_block(body, out);
        }
        ast::Stmt::ForEach { iter, body, .. } => {
            collect_macro_invocations(iter, out);
            collect_macro_invocations_block(body, out);
        }
        ast::Stmt::GuardLet { value, els, .. } => {
            collect_macro_invocations(value, out);
            collect_macro_invocations_block(els, out);
        }
        ast::Stmt::IfLet {
            segs, then, els, ..
        } => {
            for seg in segs {
                match seg {
                    ast::LetChainSeg::Pattern(_, scrut, _) => collect_macro_invocations(scrut, out),
                    ast::LetChainSeg::Cond(cond) => collect_macro_invocations(cond, out),
                }
            }
            collect_macro_invocations_block(then, out);
            if let Some(els) = els {
                match &**els {
                    ast::StmtOrBlock::Block(block) => collect_macro_invocations_block(block, out),
                    ast::StmtOrBlock::If(inner) => collect_macro_invocations_stmt(inner, out),
                }
            }
        }
        ast::Stmt::WhileLet { segs, body, .. } => {
            for seg in segs {
                match seg {
                    ast::LetChainSeg::Pattern(_, scrut, _) => collect_macro_invocations(scrut, out),
                    ast::LetChainSeg::Cond(cond) => collect_macro_invocations(cond, out),
                }
            }
            collect_macro_invocations_block(body, out);
        }
        ast::Stmt::LetPattern { value, els, .. } => {
            collect_macro_invocations(value, out);
            if let Some(els) = els {
                collect_macro_invocations_block(els, out);
            }
        }
        ast::Stmt::LocalFn(decl) => collect_macro_invocations_block(&decl.body, out),
        _ => {}
    }
}

/// Closure24: plainly visible providers after
/// collision forcing: when two providers carry the
/// same declaration key (same name and signature,
/// or two generics of one name), the first wins the
/// plain name and the later copy is reached
/// qualified only — it must not join the plain
/// overload set and make the call ambiguous.
/// The free-function name a declaration key
/// (`fn:pick(Int)`, generic `decl:pick`) provides,
/// when `is_fn` confirms the name is a function.
fn fn_provider_name(key: &str, is_fn: impl Fn(&str) -> bool) -> Option<&str> {
    match key.strip_prefix("fn:") {
        Some(rest) => rest.split('(').next(),
        None => key.strip_prefix("decl:").filter(|rest| is_fn(rest)),
    }
}

fn visible_fn_providers(providers: &[(String, String, String)]) -> Vec<(String, String, String)> {
    let mut seen_keys: Vec<String> = Vec::new();
    let mut out = Vec::new();
    for provider in providers {
        if seen_keys.contains(&provider.2) {
            continue;
        }
        seen_keys.push(provider.2.clone());
        out.push(provider.clone());
    }
    out
}

fn plain_scope_target(name: &str, providers: &[(String, String, String)]) -> Option<String> {
    let mut targets: Vec<String> = Vec::new();
    for (visible, target, _) in providers {
        if visible == name && !targets.contains(target) {
            targets.push(target.clone());
        }
    }
    match targets.len() {
        0 => None,
        1 if targets[0] == name => None,
        1 => Some(targets.into_iter().next().unwrap()),
        _ => Some(scope_set_name(name, &targets)),
    }
}

/// Closure23r2: record qualified function references
/// (`qualifier::name`, `qualifier::name::<T>(...)`)
/// in one file's own items whose alias-map target is
/// still the plain name. When the merged program
/// turns out to declare that name more than once,
/// the loader restarts with the name pinned, so the
/// qualified form reaches its file's overload alone.
fn scan_qualified_fn_refs(
    items: &[ast::Item],
    macros: &[parser::MacroDecl],
    alias_maps: &[(String, RenameMap)],
    out: &mut std::collections::HashSet<String>,
) {
    fn note(
        qualifier: &str,
        member: &str,
        alias_maps: &[(String, RenameMap)],
        out: &mut std::collections::HashSet<String>,
    ) {
        for (alias, map) in alias_maps {
            if alias == qualifier && map.get(member).is_some_and(|target| target == member) {
                out.insert(member.to_string());
            }
        }
    }
    fn expr(
        e: &ast::Expr,
        alias_maps: &[(String, RenameMap)],
        out: &mut std::collections::HashSet<String>,
    ) {
        match &e.kind {
            ast::ExprKind::Qualified(parts) if parts.len() == 2 => {
                note(&parts[0], &parts[1], alias_maps, out);
            }
            ast::ExprKind::GenericCall(name, _, args) => {
                if let Some((qualifier, member)) = name.split_once("::") {
                    if !member.contains("::") {
                        note(qualifier, member, alias_maps, out);
                    }
                }
                for a in args {
                    expr(a, alias_maps, out);
                }
            }
            ast::ExprKind::Call(callee, args) => {
                expr(callee, alias_maps, out);
                for a in args {
                    expr(a, alias_maps, out);
                }
            }
            ast::ExprKind::Unary(_, inner)
            | ast::ExprKind::Try(inner)
            | ast::ExprKind::Await(inner)
            | ast::ExprKind::Yield(inner)
            | ast::ExprKind::YieldFrom(inner)
            | ast::ExprKind::Spread(inner)
            | ast::ExprKind::DeferExpr(inner)
            | ast::ExprKind::Field(inner, _) => expr(inner, alias_maps, out),
            ast::ExprKind::Binary(_, a, b)
            | ast::ExprKind::Index(a, b)
            | ast::ExprKind::Coalesce(a, b) => {
                expr(a, alias_maps, out);
                expr(b, alias_maps, out);
            }
            ast::ExprKind::StructLit(_, fields) => {
                for (_, v, _) in fields {
                    expr(v, alias_maps, out);
                }
            }
            ast::ExprKind::ListLit(items)
            | ast::ExprKind::TupleLit(items)
            | ast::ExprKind::SpreadList(items) => {
                for i in items {
                    expr(i, alias_maps, out);
                }
            }
            ast::ExprKind::Lambda { body, .. } | ast::ExprKind::AsyncLambda { body, .. } => {
                expr(body, alias_maps, out)
            }
            ast::ExprKind::If(cond, then, els) => {
                expr(cond, alias_maps, out);
                block(then, alias_maps, out);
                block(els, alias_maps, out);
            }
            ast::ExprKind::Match(scrut, arms) | ast::ExprKind::When(scrut, arms) => {
                expr(scrut, alias_maps, out);
                for arm in arms {
                    if let Some(g) = &arm.guard {
                        expr(g, alias_maps, out);
                    }
                    match &arm.body {
                        ast::ArmBody::Expr(e) => expr(e, alias_maps, out),
                        ast::ArmBody::Block(b) => block(b, alias_maps, out),
                    }
                }
            }
            ast::ExprKind::Block(b) | ast::ExprKind::Defer(b) => block(b, alias_maps, out),
            ast::ExprKind::Guard { cond, els } => {
                expr(cond, alias_maps, out);
                block(els, alias_maps, out);
            }
            ast::ExprKind::Select(arms) => {
                for arm in arms {
                    match &arm.kind {
                        ast::SelectArmKind::Recv { channel, .. } => expr(channel, alias_maps, out),
                        ast::SelectArmKind::Send { channel, value, .. } => {
                            expr(channel, alias_maps, out);
                            expr(value, alias_maps, out);
                        }
                        ast::SelectArmKind::Timeout(e) => expr(e, alias_maps, out),
                        ast::SelectArmKind::Default => {}
                    }
                    block(&arm.body, alias_maps, out);
                }
            }
            ast::ExprKind::MacroCall(_, args) => {
                for a in args {
                    expr(a, alias_maps, out);
                }
            }
            ast::ExprKind::NamedArg(_, v) => expr(v, alias_maps, out),
            ast::ExprKind::SafeNav(recv, _, args) => {
                expr(recv, alias_maps, out);
                if let Some(args) = args {
                    for a in args {
                        expr(a, alias_maps, out);
                    }
                }
            }
            ast::ExprKind::IfLet(segs, then, els) => {
                for seg in segs {
                    match seg {
                        ast::LetChainSeg::Pattern(_, scrut, _) => expr(scrut, alias_maps, out),
                        ast::LetChainSeg::Cond(cond) => expr(cond, alias_maps, out),
                    }
                }
                block(then, alias_maps, out);
                block(els, alias_maps, out);
            }
            ast::ExprKind::Interp(segs) => {
                for seg in segs {
                    if let ast::InterpSeg::Expr(e) = seg {
                        expr(e, alias_maps, out);
                    }
                }
            }
            _ => {}
        }
    }
    fn block(
        b: &ast::Block,
        alias_maps: &[(String, RenameMap)],
        out: &mut std::collections::HashSet<String>,
    ) {
        for stmt in &b.stmts {
            match stmt {
                ast::Stmt::Let { value, .. }
                | ast::Stmt::LetTuple { value, .. }
                | ast::Stmt::Return(Some(value), _)
                | ast::Stmt::Expr(value) => expr(value, alias_maps, out),
                ast::Stmt::Assign { place, value, .. } => {
                    expr(place, alias_maps, out);
                    expr(value, alias_maps, out);
                }
                ast::Stmt::If {
                    cond, then, els, ..
                } => {
                    expr(cond, alias_maps, out);
                    block(then, alias_maps, out);
                    if let Some(els) = els {
                        match &**els {
                            ast::StmtOrBlock::Block(b) => block(b, alias_maps, out),
                            ast::StmtOrBlock::If(inner) => block(
                                &ast::Block {
                                    stmts: vec![(**inner).clone()],
                                    tail: None,
                                    span: inner_span(inner),
                                },
                                alias_maps,
                                out,
                            ),
                        }
                    }
                }
                ast::Stmt::While {
                    cond,
                    body,
                    invariants,
                    variant,
                    ..
                } => {
                    expr(cond, alias_maps, out);
                    for e in invariants {
                        expr(e, alias_maps, out);
                    }
                    if let Some(e) = variant {
                        expr(e, alias_maps, out);
                    }
                    block(body, alias_maps, out);
                }
                ast::Stmt::For {
                    from,
                    to,
                    body,
                    invariants,
                    variant,
                    ..
                } => {
                    expr(from, alias_maps, out);
                    expr(to, alias_maps, out);
                    for e in invariants {
                        expr(e, alias_maps, out);
                    }
                    if let Some(e) = variant {
                        expr(e, alias_maps, out);
                    }
                    block(body, alias_maps, out);
                }
                ast::Stmt::ForEach {
                    iter,
                    body,
                    invariants,
                    variant,
                    ..
                } => {
                    expr(iter, alias_maps, out);
                    for e in invariants {
                        expr(e, alias_maps, out);
                    }
                    if let Some(e) = variant {
                        expr(e, alias_maps, out);
                    }
                    block(body, alias_maps, out);
                }
                ast::Stmt::GuardLet { value, els, .. } => {
                    expr(value, alias_maps, out);
                    block(els, alias_maps, out);
                }
                ast::Stmt::IfLet {
                    segs, then, els, ..
                } => {
                    for seg in segs {
                        match seg {
                            ast::LetChainSeg::Pattern(_, scrut, _) => expr(scrut, alias_maps, out),
                            ast::LetChainSeg::Cond(cond) => expr(cond, alias_maps, out),
                        }
                    }
                    block(then, alias_maps, out);
                    if let Some(els) = els {
                        match &**els {
                            ast::StmtOrBlock::Block(b) => block(b, alias_maps, out),
                            ast::StmtOrBlock::If(inner) => {
                                let wrapped = ast::Block {
                                    stmts: vec![(**inner).clone()],
                                    tail: None,
                                    span: inner_span(inner),
                                };
                                block(&wrapped, alias_maps, out);
                            }
                        }
                    }
                }
                ast::Stmt::WhileLet { segs, body, .. } => {
                    for seg in segs {
                        match seg {
                            ast::LetChainSeg::Pattern(_, scrut, _) => expr(scrut, alias_maps, out),
                            ast::LetChainSeg::Cond(cond) => expr(cond, alias_maps, out),
                        }
                    }
                    block(body, alias_maps, out);
                }
                ast::Stmt::LetPattern { value, els, .. } => {
                    expr(value, alias_maps, out);
                    if let Some(els) = els {
                        block(els, alias_maps, out);
                    }
                }
                ast::Stmt::LocalFn(decl) => fn_decl(decl, alias_maps, out),
                _ => {}
            }
        }
        if let Some(tail) = &b.tail {
            expr(tail, alias_maps, out);
        }
    }
    fn inner_span(stmt: &ast::Stmt) -> diag::Span {
        match stmt {
            ast::Stmt::If { span, .. } => *span,
            _ => diag::Span::new(1, 1),
        }
    }
    fn fn_decl(
        f: &ast::FnDecl,
        alias_maps: &[(String, RenameMap)],
        out: &mut std::collections::HashSet<String>,
    ) {
        for d in f.defaults.iter().flatten() {
            expr(d, alias_maps, out);
        }
        for e in f.requires.iter().chain(f.ensures.iter()) {
            expr(e, alias_maps, out);
        }
        block(&f.body, alias_maps, out);
    }
    for item in items {
        match item {
            ast::Item::Fn(f) => fn_decl(f, alias_maps, out),
            ast::Item::Const(c) => expr(&c.value, alias_maps, out),
            ast::Item::Impl(im) => {
                for (_, _, init, _) in &im.companion_statics {
                    expr(init, alias_maps, out);
                }
                for m in &im.methods {
                    fn_decl(m, alias_maps, out);
                }
            }
            ast::Item::Class(c) => {
                for field in &c.fields {
                    if let Some(d) = &field.default {
                        expr(d, alias_maps, out);
                    }
                }
                for inv in &c.invariants {
                    expr(inv, alias_maps, out);
                }
                for m in &c.methods {
                    fn_decl(&m.decl, alias_maps, out);
                }
            }
            ast::Item::Struct(s) => {
                for (_, _, _, init, _) in &s.special_fields {
                    expr(init, alias_maps, out);
                }
            }
            ast::Item::Trait(t) => {
                for m in &t.methods {
                    for e in m.requires.iter().chain(m.ensures.iter()) {
                        expr(e, alias_maps, out);
                    }
                }
            }
            ast::Item::Actor(a) => {
                for m in &a.methods {
                    fn_decl(m, alias_maps, out);
                }
            }
            ast::Item::Macro(m) => expr(&m.body, alias_maps, out),
            _ => {}
        }
    }
    for m in macros {
        expr(&m.body, alias_maps, out);
    }
}

struct Loader {
    /// Canonical paths on the current import chain (cycle detection).
    stack: Vec<std::path::PathBuf>,
    /// Canonical paths fully loaded plainly: a diamond import is
    /// loaded once and later imports of it contribute no
    /// duplicate items.
    done: std::collections::HashSet<std::path::PathBuf>,
    files: Vec<String>,
    file_ids: std::collections::HashMap<std::path::PathBuf, usize>,
    packages: Vec<tools::ResolvedPackage>,
    /// Project context by manifest directory.
    context_cache:
        std::collections::HashMap<std::path::PathBuf, Result<tools::ProjectContext, String>>,
    /// Registry/vendor search dirs and lock pins accumulated from
    /// every project context seen so far, so a transitive import
    /// inside a vendored/registry package still resolves against
    /// the root project's vendor directory and lockfile.
    seen_extra: Vec<std::path::PathBuf>,
    seen_pins: Vec<tools::LockedDep>,
    /// Versions chosen by dependency-graph resolution, when the
    /// caller resolved the graph first: name -> [(version,
    /// local dir)]. Several versions of one name appear when
    /// incompatible majors resolve side by side; the importer's
    /// declared requirement picks which one it loads.
    preferred: std::collections::HashMap<String, Vec<(String, Option<std::path::PathBuf>)>>,
    /// Closure22: the caller resolved the dependency
    /// graph for this build/test, so `pkg:` imports
    /// may only load packages visible in that graph's
    /// scope subset — a dev/build/unenabled-optional
    /// (or undeclared) package must not fall through
    /// to a registry "latest" load.
    graph_resolved: bool,
    rich_import_counter: usize,
    /// Closure26: (entry, sanitized alias) rich
    /// alias copies already emitted under their
    /// final `alias$` names, so two files alias-
    /// importing (or alias-re-exporting) one entry
    /// under one alias share the copy instead of
    /// emitting duplicate declarations.
    alias_copies_loaded: std::collections::HashSet<(std::path::PathBuf, String)>,
    /// Harvested own-declaration info per entry file.
    raw_cache: std::collections::HashMap<std::path::PathBuf, Option<std::rc::Rc<RawFile>>>,
    raw_stack: Vec<std::path::PathBuf>,
    /// Closure22: the plain assignment of every entry
    /// plain-imported so far (see the module comment).
    plain_assignments: std::collections::HashMap<std::path::PathBuf, PlainAssignment>,
    /// Declaration keys already provided by a plain
    /// copy, and the entry providing each.
    plain_decl_keys: std::collections::HashMap<String, std::path::PathBuf>,
    /// Mangle prefixes already taken, and by which
    /// entry: a third distinct entry under one alias
    /// gets a disambiguated prefix, never a duplicate
    /// mangled name.
    prefix_owners: std::collections::HashMap<String, std::path::PathBuf>,
    assignment_stack: Vec<std::path::PathBuf>,
    /// (canonical entry, mangle prefix) -> rename map
    /// of copies already emitted, so two importers of
    /// a mangled copy share it.
    mangled_packages: std::collections::HashMap<(std::path::PathBuf, String), RenameMap>,
    /// Closure23: entries forced to mangle because a
    /// file's own declaration collides with theirs
    /// (learned on a previous load pass; see
    /// `note_own_collisions` and the restart loop in
    /// `frontend_opts_preferred`). The importing
    /// file's own declaration keeps the plain name;
    /// the import is reached qualified.
    forced_mangle: std::collections::HashSet<std::path::PathBuf>,
    /// Entries this pass learned must mangle.
    discovered_mangle: std::collections::HashSet<std::path::PathBuf>,
    /// Closure23r2: function names whose plain-copy
    /// declarations are pinned on this pass (learned
    /// on a previous pass: a qualified reference to
    /// the name exists and the merged program has
    /// more than one declaration of it, so the
    /// qualified form must reach its file's overload
    /// alone instead of resolving by argument types
    /// across files).
    pin_names: std::collections::HashSet<String>,
    /// Qualified function references seen this pass
    /// whose target is the plain name (candidates for
    /// pinning on the restart pass).
    qualified_fn_names: std::collections::HashSet<String>,
    /// Closure24: plain function references seen this
    /// pass whose name has a provider visible in the
    /// referencing file (candidates for pinning on
    /// the restart pass, so the plain reference
    /// resolves among its file's providers alone).
    plain_fn_names: std::collections::HashSet<String>,
    /// Closure24: the root entry file, whose own
    /// pinned declarations rename under a root pin
    /// suffix (it has no plain assignment).
    root_entry: Option<std::path::PathBuf>,
    /// Pin suffixes already taken, and by which entry.
    pin_prefix_owners: std::collections::HashMap<String, std::path::PathBuf>,
}

/// Snapshot of the plain-assignment registries,
/// restored after a rich (alias/names) subtree:
/// declarations inside it are all renamed, so its
/// plain assignments must not trigger mangling (or
/// claim plain names) outside it.
struct RegistrySnapshot {
    plain_assignments: std::collections::HashMap<std::path::PathBuf, PlainAssignment>,
    plain_decl_keys: std::collections::HashMap<String, std::path::PathBuf>,
    prefix_owners: std::collections::HashMap<String, std::path::PathBuf>,
    pin_prefix_owners: std::collections::HashMap<String, std::path::PathBuf>,
    mangled_packages: std::collections::HashMap<(std::path::PathBuf, String), RenameMap>,
    discovered_mangle: std::collections::HashSet<std::path::PathBuf>,
    alias_copies_loaded: std::collections::HashSet<(std::path::PathBuf, String)>,
}

impl Loader {
    fn new() -> Self {
        Self {
            stack: Vec::new(),
            done: std::collections::HashSet::new(),
            files: Vec::new(),
            file_ids: std::collections::HashMap::new(),
            packages: Vec::new(),
            context_cache: std::collections::HashMap::new(),
            seen_extra: Vec::new(),
            seen_pins: Vec::new(),
            preferred: std::collections::HashMap::new(),
            graph_resolved: false,
            rich_import_counter: 0,
            alias_copies_loaded: std::collections::HashSet::new(),
            raw_cache: std::collections::HashMap::new(),
            raw_stack: Vec::new(),
            plain_assignments: std::collections::HashMap::new(),
            plain_decl_keys: std::collections::HashMap::new(),
            prefix_owners: std::collections::HashMap::new(),
            assignment_stack: Vec::new(),
            mangled_packages: std::collections::HashMap::new(),
            forced_mangle: std::collections::HashSet::new(),
            discovered_mangle: std::collections::HashSet::new(),
            pin_names: std::collections::HashSet::new(),
            qualified_fn_names: std::collections::HashSet::new(),
            plain_fn_names: std::collections::HashSet::new(),
            root_entry: None,
            pin_prefix_owners: std::collections::HashMap::new(),
        }
    }

    /// Closure23: record plain-import entries whose
    /// declarations collide (by exact declaration
    /// key, so overload-compatible functions do not
    /// count) with the own declarations of `entry`.
    /// The caller restarts the load with those
    /// entries forced to mangle: the own declaration
    /// keeps the plain name and the import is
    /// reached qualified, exactly like an
    /// import-vs-import collision.
    fn note_own_collisions(&mut self, entry: &std::path::Path, keys: &[String]) {
        for key in keys {
            if let Some(owner) = self.plain_decl_keys.get(key) {
                if owner != entry {
                    self.discovered_mangle.insert(owner.clone());
                }
            }
        }
    }

    /// Project context of the nearest yev.toml at or above `dir`
    /// (dependencies, workspace locals, vendor dirs, lock pins).
    fn declared_context(
        &mut self,
        dir: &std::path::Path,
    ) -> Result<Option<tools::ProjectContext>, String> {
        let mut cur = Some(dir);
        while let Some(d) = cur {
            if d.join("yev.toml").is_file() {
                let ctx = self
                    .context_cache
                    .entry(d.to_path_buf())
                    .or_insert_with(|| tools::project_context(d))
                    .clone()?;
                for extra in &ctx.extra {
                    if !self.seen_extra.contains(extra) {
                        self.seen_extra.push(extra.clone());
                    }
                }
                for pin in ctx.pins() {
                    if !self
                        .seen_pins
                        .iter()
                        .any(|p| p.name == pin.name && p.version == pin.version)
                    {
                        self.seen_pins.push(pin);
                    }
                }
                return Ok(Some(ctx));
            }
            cur = d.parent();
        }
        Ok(None)
    }

    /// Resolve `import "pkg:name"` from `importer_dir`: a path
    /// dependency or workspace member resolves from the local tree,
    /// a lock pin that satisfies the requirement wins over newer
    /// published versions, otherwise the highest version satisfying
    /// the declared requirement (latest stable when undeclared).
    fn resolve_import(
        &mut self,
        pkg: &str,
        importer_dir: &std::path::Path,
    ) -> Result<tools::ResolvedPackage, String> {
        let ctx = self.declared_context(importer_dir)?;
        // Every requirement the importer declares on this
        // package (normal, optional, host-matching target).
        let reqs: Vec<String> = match &ctx {
            Some(ctx) => {
                let m = &ctx.manifest;
                let mut reqs: Vec<String> = tools::effective_dependencies(m, None)
                    .into_iter()
                    .filter(|(n, _)| n == pkg)
                    .map(|(_, v)| v)
                    .collect();
                for (n, v) in &m.optional_dependencies {
                    if n == pkg && !reqs.contains(v) {
                        reqs.push(v.clone());
                    }
                }
                // Optional target dependencies a feature may
                // have enabled (closure12 stage 9): their
                // requirement still picks the version to load.
                for (target, n, v, optional) in &m.target_dependencies {
                    if *optional
                        && n == pkg
                        && tools::host_target_matches(target)
                        && !reqs.contains(v)
                    {
                        reqs.push(v.clone());
                    }
                }
                // Closure18: in a test build the declared
                // dev-dependency requirement picks the
                // version, like a normal dependency's.
                if test_build() {
                    for (n, v) in &m.dev_dependencies {
                        if n == pkg && !reqs.contains(v) {
                            reqs.push(v.clone());
                        }
                    }
                }
                // Closure23: in a build script only
                // the declared build-dependency
                // requirement picks the version (a
                // normal declaration of the same alias
                // at another requirement must not
                // veto the build copy).
                if build_script_build() {
                    reqs = m
                        .build_dependencies
                        .iter()
                        .filter(|(n, _)| n == pkg)
                        .map(|(_, v)| v.clone())
                        .collect();
                }
                reqs
            }
            None => Vec::new(),
        };
        let req = reqs.first().cloned();
        // Closure17: a renamed dependency is imported by
        // its alias but resolved (graph preference, lock
        // pin, registry, local package name) by the real
        // package name.
        let real_pkg: String = match &ctx {
            Some(ctx) => ctx.manifest.real_dependency_name(pkg).to_string(),
            None => pkg.to_string(),
        };
        let alias = pkg;
        let pkg = real_pkg.as_str();
        if let Some(candidates) = self.preferred.get(pkg).cloned() {
            // Closure22: when the importer declares a
            // path (or dev-path, in a test build)
            // source for this alias, that tree is the
            // entry it loads, even when another local
            // source of the same package at the same
            // version also satisfies the requirement.
            if let Some(ctx) = &ctx {
                let published = ctx.dir.join("yev-package.json").is_file();
                if !published {
                    let declared_dir = if build_script_build() {
                        ctx.manifest
                            .build_path_dependency(alias)
                            .or_else(|| ctx.manifest.path_dependency(alias))
                    } else {
                        ctx.manifest.path_dependency(alias).or_else(|| {
                            if test_build() {
                                ctx.manifest.dev_path_dependency(alias)
                            } else {
                                None
                            }
                        })
                    }
                    .map(|path| ctx.dir.join(path));
                    // A plain dependency naming a
                    // workspace member loads that
                    // member's tree (closure23: the
                    // member whose version satisfies
                    // the requirement, when several
                    // members declare the name).
                    let declared_dir = match declared_dir {
                        Some(dir) => Some(dir),
                        None if alias == pkg => pick_workspace_member(ctx, pkg, &reqs)?,
                        None => None,
                    };
                    if let Some(declared_dir) = declared_dir {
                        let declared_canon = declared_dir
                            .canonicalize()
                            .unwrap_or_else(|_| declared_dir.clone());
                        if candidates.iter().any(|(_, local_dir)| {
                            local_dir.as_ref().is_some_and(|dir| {
                                dir.canonicalize().unwrap_or_else(|_| dir.clone()) == declared_canon
                            })
                        }) {
                            return tools::resolve_local_package(&declared_dir, pkg);
                        }
                    }
                }
            }
            // Closure24: a dist-tag requirement picks
            // the version its channel currently
            // resolves to among the graph candidates
            // (renamed `latest` beside a ranged alias
            // at another major), instead of matching
            // every candidate and reporting ambiguity.
            // When the same alias also declares a
            // ranged requirement and a lock pin
            // satisfies it, the pin is the assignment
            // (the resolver honours it the same way),
            // even if the channel has since moved.
            let channel_version = reqs
                .iter()
                .find_map(|r| tools::requirement_dist_tag(r))
                .and_then(|tag| {
                    tools::resolve_package(pkg, Some(tag), &self.seen_extra.clone())
                        .ok()
                        .map(|resolved| resolved.version)
                });
            let ranged_reqs: Vec<&String> = reqs
                .iter()
                .filter(|r| tools::requirement_dist_tag(r).is_none())
                .collect();
            let lock_pick = if channel_version.is_some() && !ranged_reqs.is_empty() {
                self.seen_pins
                    .iter()
                    .filter(|pin| pin.name == pkg)
                    .find(|pin| {
                        ranged_reqs
                            .iter()
                            .all(|r| tools::requirement_matches(r, &pin.version))
                            && candidates.iter().any(|(v, _)| v == &pin.version)
                    })
                    .map(|pin| pin.version.clone())
            } else {
                None
            };
            let satisfying: Vec<&(String, Option<std::path::PathBuf>)> = candidates
                .iter()
                .filter(|(version, _)| {
                    if let Some(pick) = &lock_pick {
                        return version == pick;
                    }
                    if let Some(channel) = &channel_version {
                        return version == channel
                            && ranged_reqs
                                .iter()
                                .all(|r| tools::requirement_matches(r, version));
                    }
                    reqs.iter().all(|r| {
                        tools::requirement_dist_tag(r).is_some()
                            || tools::requirement_matches(r, version)
                    })
                })
                .collect();
            let picked = match satisfying.len() {
                1 => Some(satisfying[0].clone()),
                0 if candidates.len() == 1 => Some(candidates[0].clone()),
                _ => None,
            };
            match picked {
                Some((version, local_dir)) => {
                    return match local_dir {
                        Some(dir) => tools::resolve_local_package(&dir, pkg),
                        None => {
                            tools::resolve_package(pkg, Some(&version), &self.seen_extra.clone())
                        }
                    };
                }
                None => {
                    return Err(format!(
                        "package `{pkg}` resolves at {} versions ({}) and the importer's                          requirement ({}) does not pick one; declare a version requirement                          for `{pkg}` in yev.toml",
                        candidates.len(),
                        candidates
                            .iter()
                            .map(|(v, _)| v.as_str())
                            .collect::<Vec<_>>()
                            .join(", "),
                        if reqs.is_empty() {
                            "none declared".to_string()
                        } else {
                            reqs.join(", ")
                        }
                    ));
                }
            }
        }
        if self.graph_resolved {
            return Err(format!(
                "package `{pkg}` is not visible in this {} build: it is undeclared, \
                 dev/build-only, or an optional dependency no enabled feature turned on \
                 (declare it in [dependencies]{} or enable the feature that turns it on)",
                if test_build() {
                    "test"
                } else if build_script_build() {
                    "build-script"
                } else {
                    "normal"
                },
                if test_build() {
                    " or [dev-dependencies]"
                } else if build_script_build() {
                    " or [build-dependencies]"
                } else {
                    ""
                }
            ));
        }
        let Some(ctx) = ctx else {
            return tools::resolve_package(pkg, None, &self.seen_extra.clone());
        };
        let manifest = &ctx.manifest;
        // A published package (yev-package.json present) never
        // honours path dependencies or workspace shadowing: its
        // dependencies resolve from the registry/vendor like the
        // graph resolver does.
        let published = ctx.dir.join("yev-package.json").is_file();
        if !published {
            // Path dependencies are declared under
            // the alias (closure17). Closure18: a
            // dev-dependency path resolves in test
            // builds only. Closure23: a
            // build-dependency path resolves in build
            // scripts only, and wins there over a
            // normal path declaration of the alias.
            let local_dir = if build_script_build() {
                manifest
                    .build_path_dependency(alias)
                    .or_else(|| manifest.path_dependency(alias))
            } else {
                manifest.path_dependency(alias).or_else(|| {
                    if test_build() {
                        manifest.dev_path_dependency(alias)
                    } else {
                        None
                    }
                })
            }
            .map(|path| ctx.dir.join(path));
            let local_dir = match local_dir {
                Some(dir) => Some(dir),
                None => pick_workspace_member(&ctx, pkg, &reqs)?,
            };
            if let Some(local_dir) = local_dir {
                let resolved = tools::resolve_local_package(&local_dir, pkg)?;
                if let Some(req) = reqs
                    .iter()
                    .find(|r| !tools::requirement_matches(r, &resolved.version))
                {
                    return Err(format!(
                            "local package `{pkg}` {} at {} does not satisfy                              requirement `{req}`",
                            resolved.version,
                            local_dir.display()
                        ));
                }
                return Ok(resolved);
            }
        }
        let extra = self.seen_extra.clone();
        // A lock pin satisfying the importer's requirements
        // wins (a dist-tag requirement honours the pin recorded
        // from its channel resolution, like the graph resolver;
        // `yevc update` re-resolves).
        if let Some(pin) = self.seen_pins.iter().find(|p| {
            p.name == pkg
                // Closure21/22: a dev-only pin is
                // honoured only in test builds, and
                // build/optional pins never load program
                // code; a normal build must not be
                // pulled to a dev/build/optional version
                // (or load such a package by pin).
                // Feature-enabled optionals load through
                // the graph-resolved preferred set.
                && (!p.dev || test_build())
                && (!p.build || build_script_build())
                && !p.optional
                && reqs.iter().all(|r| {
                    tools::requirement_dist_tag(r).is_some()
                        || tools::requirement_matches(r, &p.version)
                })
        }) {
            let version = pin.version.clone();
            return tools::resolve_package(pkg, Some(&version), &extra);
        }
        tools::resolve_package(pkg, req.as_deref(), &extra)
    }

    fn registry_snapshot(&self) -> RegistrySnapshot {
        RegistrySnapshot {
            plain_assignments: self.plain_assignments.clone(),
            plain_decl_keys: self.plain_decl_keys.clone(),
            prefix_owners: self.prefix_owners.clone(),
            pin_prefix_owners: self.pin_prefix_owners.clone(),
            mangled_packages: self.mangled_packages.clone(),
            discovered_mangle: self.discovered_mangle.clone(),
            alias_copies_loaded: self.alias_copies_loaded.clone(),
        }
    }

    fn registry_restore(&mut self, snapshot: RegistrySnapshot) {
        self.plain_assignments = snapshot.plain_assignments;
        self.plain_decl_keys = snapshot.plain_decl_keys;
        self.prefix_owners = snapshot.prefix_owners;
        self.pin_prefix_owners = snapshot.pin_prefix_owners;
        self.mangled_packages = snapshot.mangled_packages;
        // Closure23: own-collision discoveries inside
        // a rich subtree still force the colliding
        // entry to mangle on the restart pass (its
        // plain assignments are discarded, the
        // collision is not).
        self.discovered_mangle.extend(snapshot.discovered_mangle);
        // Closure26: alias copies emitted inside a
        // rich subtree are renamed again by the
        // outer copy, so they do not count as
        // emitted under their final names.
        self.alias_copies_loaded = snapshot.alias_copies_loaded;
    }

    /// Resolve one import statement to its entry and
    /// identity (see `ImportIdentity`).
    fn import_identity(
        &mut self,
        rel: &str,
        importer_dir: &std::path::Path,
    ) -> Result<ImportIdentity, String> {
        // Closure23 round 2: `import "generated:<file>";`
        // names a file the importing package's build
        // script generated into
        // `build/build-out/<name>-<version>/`, without
        // a file-path import into `build/` that breaks
        // when the version changes. Plain, alias,
        // names and re-export forms all resolve here.
        // The file must stay inside the output
        // directory: `..`, an absolute path and a
        // symlink out of it all refuse by name.
        if let Some(generated) = rel.strip_prefix("generated:") {
            let ctx = self.declared_context(importer_dir)?.ok_or_else(|| {
                format!(
                    "import `{rel}` needs a yev.toml at or above {} to name the \
                     package whose build output it reads",
                    importer_dir.display()
                )
            })?;
            let out_dir = ctx
                .dir
                .join("build")
                .join("build-out")
                .join(format!("{}-{}", ctx.manifest.name, ctx.manifest.version));
            let generated_path = std::path::Path::new(generated);
            if generated.is_empty()
                || generated_path.is_absolute()
                || generated_path
                    .components()
                    .any(|c| matches!(c, std::path::Component::ParentDir))
            {
                return Err(format!(
                    "import `{rel}` must name a relative path inside the build \
                     script output directory {}",
                    out_dir.display()
                ));
            }
            let dep_path = out_dir.join(generated_path);
            let entry = dep_path.canonicalize().map_err(|_| {
                // Closure24: name the package, its
                // build script and whether this file is
                // a declared `[build] include`, so the
                // remedy is exact on every path that
                // reaches the loader (check/lint/doc
                // preflight covers the entry itself;
                // a dependency's entry or a plain file
                // import lands here).
                format!(
                    "cannot read import `{rel}` ({}): the generated file does not \
                     exist; package `{}` {} declares build script `{}`{}, which \
                     has not run (or did not produce it); run it first with \
                     --allow-build-scripts (`yevc check <entry> \
                     --allow-build-scripts`, or `yevc build` / `yevc test` with \
                     --allow-build-scripts) only if you trust this code",
                    dep_path.display(),
                    ctx.manifest.name,
                    ctx.manifest.version,
                    ctx.manifest.build_script.as_deref().unwrap_or("<none>"),
                    if ctx.manifest.build_includes.iter().any(|i| i == generated) {
                        " and this file in [build] include"
                    } else {
                        ""
                    }
                )
            })?;
            let out_canon = out_dir.canonicalize().unwrap_or_else(|_| out_dir.clone());
            if !entry.starts_with(&out_canon) {
                return Err(format!(
                    "import `{rel}` ({}) escapes the build script output \
                     directory {}; refusing it",
                    entry.display(),
                    out_canon.display()
                ));
            }
            let qualifier_raw = generated_path
                .parent()
                .and_then(|parent| parent.file_name())
                .map(|name| name.to_string_lossy().into_owned())
                .filter(|name| sanitize_ident(name) != "_" && !name.is_empty())
                .unwrap_or_else(|| {
                    generated_path
                        .file_stem()
                        .map(|stem| stem.to_string_lossy().into_owned())
                        .unwrap_or_else(|| "generated".to_string())
                });
            let qualifier = sanitize_ident(&qualifier_raw);
            return Ok(ImportIdentity {
                display: dep_path.display().to_string(),
                group: format!("file:{}", entry.display()),
                hidden_prefix: qualifier.clone(),
                qualifier_raw,
                qualifier,
                qualifier_authored: false,
                entry,
                version: None,
            });
        }
        if let Some(pkg) = rel.strip_prefix("pkg:") {
            let resolved = self.resolve_import(pkg, importer_dir)?;
            let entry = resolved
                .entry
                .canonicalize()
                .map_err(|e| format!("cannot read import `{rel}`: {e}"))?;
            if !self.packages.iter().any(|p| {
                p.name == resolved.name
                    && p.version == resolved.version
                    && p.entry.canonicalize().ok().as_ref() == Some(&entry)
            }) {
                self.packages.push(resolved.clone());
            }
            let real = sanitize_ident(&resolved.name);
            let version: String = resolved
                .version
                .chars()
                .map(|c| if c.is_ascii_alphanumeric() { c } else { '_' })
                .collect();
            Ok(ImportIdentity {
                entry,
                display: resolved.entry.display().to_string(),
                group: format!("pkg:{}", resolved.name),
                qualifier_raw: pkg.to_string(),
                qualifier: sanitize_ident(pkg),
                qualifier_authored: true,
                // One `$` only in mangled names
                // (`pkg_core_2_0_0$core_value`): names
                // with several `$` segments are read as
                // owner/method encodings downstream.
                hidden_prefix: format!("pkg_{real}_{version}"),
                version: Some(resolved.version.clone()),
            })
        } else {
            let dep_path = importer_dir.join(rel);
            let entry = dep_path
                .canonicalize()
                .map_err(|e| format!("cannot read import `{rel}` ({}): {e}", dep_path.display()))?;
            // A file import's qualifier is its parent
            // directory as written (`v2/util.yev` is
            // reached as `v2::name`), falling back to
            // the file stem for a bare `util.yev`.
            let rel_path = std::path::Path::new(rel);
            let qualifier_raw = rel_path
                .parent()
                .and_then(|parent| parent.file_name())
                .map(|name| name.to_string_lossy().into_owned())
                .filter(|name| sanitize_ident(name) != "_" && !name.is_empty())
                .unwrap_or_else(|| {
                    rel_path
                        .file_stem()
                        .map(|stem| stem.to_string_lossy().into_owned())
                        .unwrap_or_else(|| "import".to_string())
                });
            let qualifier = sanitize_ident(&qualifier_raw);
            Ok(ImportIdentity {
                display: dep_path.display().to_string(),
                group: format!("file:{}", entry.display()),
                hidden_prefix: qualifier.clone(),
                qualifier_raw,
                qualifier,
                qualifier_authored: false,
                entry,
                version: None,
            })
        }
    }

    /// Harvest one file's own declarations, macros and
    /// contract seed. The file is parsed with the seed
    /// its own imports give it (so imported macros and
    /// contract ancestors work in the harvest parse),
    /// but only its own declarations are kept.
    /// Errors yield `None`: the real load reports them.
    fn raw_file(&mut self, entry: &std::path::Path) -> Option<std::rc::Rc<RawFile>> {
        if let Some(cached) = self.raw_cache.get(entry) {
            return cached.clone();
        }
        if self.raw_stack.contains(&entry.to_path_buf()) {
            return None;
        }
        let src = std::fs::read_to_string(entry).ok()?;
        let toks = lexer::lex(&src).ok()?;
        let imports = scan_imports(&toks);
        self.raw_stack.push(entry.to_path_buf());
        let bindings = self.file_bindings(entry, &toks);
        let mut file_parser = parser::Parser::new(toks);
        file_parser.set_source_name(&entry.display().to_string());
        file_parser.seed_contracts(&bindings.seed);
        file_parser.seed_macros(bindings.macros);
        let parsed = file_parser.parse_program();
        self.raw_stack.pop();
        let raw = parsed.ok().map(|prog| {
            let mut decls: Vec<String> = Vec::new();
            let mut fn_decls: Vec<String> = Vec::new();
            for item in &prog.items {
                if let ast::Item::Fn(f) = item {
                    if !f.name.starts_with('$') && !fn_decls.contains(&f.name) {
                        fn_decls.push(f.name.clone());
                    }
                }
                let name = decl_name(item).or_else(|| match item {
                    ast::Item::Trait(t) => Some(t.name.clone()),
                    _ => None,
                });
                if let Some(name) = name {
                    if !decls.contains(&name) {
                        decls.push(name);
                    }
                }
            }
            let mut macros = file_parser.defined_macros();
            for m in &mut macros {
                m.origin = entry.display().to_string();
            }
            let keys = decl_keys(&prog.items, &macros);
            std::rc::Rc::new(RawFile {
                decls,
                fn_decls,
                decl_keys: keys,
                macros,
                seed: file_parser.own_contract_seed(),
                imports,
            })
        });
        if let Some(raw) = &raw {
            let keys = raw.decl_keys.clone();
            self.note_own_collisions(entry, &keys);
        }
        self.raw_cache.insert(entry.to_path_buf(), raw.clone());
        raw
    }

    /// Closure24: declaration collision keys a file
    /// re-exports under renamed names
    /// (`pub import "x" { foo as bar }` -> `fn:bar(..)`),
    /// computed from the inner export without letting
    /// its plain assignments leak (rich snapshot).
    fn reexport_names_keys(&mut self, raw: &RawFile, parent: &std::path::Path) -> Vec<String> {
        let mut keys = Vec::new();
        for import in &raw.imports {
            if import.cfg.as_deref().is_some_and(|cfg| !cfg_matches(cfg)) {
                continue;
            }
            let ScannedKind::ReexportNames(names) = &import.kind else {
                continue;
            };
            let Ok(inner_identity) = self.import_identity(&import.rel, parent) else {
                continue;
            };
            let inner_export = self.rich_export(&inner_identity);
            for (name, renamed) in names {
                let renamed = renamed.clone().unwrap_or_else(|| name.clone());
                for key in &inner_export.decl_keys {
                    if let Some(key) = renamed_decl_key(key, name, &renamed) {
                        if !keys.contains(&key) {
                            keys.push(key);
                        }
                    }
                }
            }
        }
        keys
    }

    /// The plain assignment for one entry, deciding
    /// plain vs mangled on first plain import (see
    /// the module comment). Idempotent per entry.
    fn assign_plain(&mut self, identity: &ImportIdentity) -> PlainAssignment {
        if let Some(existing) = self.plain_assignments.get(&identity.entry) {
            return existing.clone();
        }
        if self.assignment_stack.contains(&identity.entry) {
            // Import cycle: the real load reports it;
            // assignment only needs to not recurse.
            return PlainAssignment {
                group: identity.group.clone(),
                prefix: None,
                pin_prefix: None,
                export: ExportInfo::default(),
            };
        }
        self.assignment_stack.push(identity.entry.clone());
        let raw = self.raw_file(&identity.entry);
        let mut keys: Vec<String> = raw
            .as_ref()
            .map(|raw| raw.decl_keys.clone())
            .unwrap_or_default();
        // Closure24: renamed re-exports collide (and
        // mangle) exactly like own declarations.
        if let Some(raw) = &raw {
            let parent = identity
                .entry
                .parent()
                .map(|p| p.to_path_buf())
                .unwrap_or_else(|| std::path::PathBuf::from("."));
            for key in self.reexport_names_keys(raw, &parent) {
                if !keys.contains(&key) {
                    keys.push(key);
                }
            }
        }
        let group_collides = self.plain_assignments.iter().any(|(entry, assignment)| {
            entry != &identity.entry
                && assignment.group == identity.group
                && assignment.prefix.is_none()
        });
        let decl_collides = keys.iter().any(|key| {
            self.plain_decl_keys
                .get(key)
                .is_some_and(|owner| owner != &identity.entry)
        });
        let prefix =
            if group_collides || decl_collides || self.forced_mangle.contains(&identity.entry) {
                let base = if identity.qualifier_authored
                    && identity.qualifier != identity.group.trim_start_matches("pkg:")
                {
                    // A renamed dependency mangles under
                    // its alias (`core2$core_value`).
                    identity.qualifier.clone()
                } else if identity.qualifier_authored {
                    identity.hidden_prefix.clone()
                } else {
                    identity.qualifier.clone()
                };
                let mut candidates = vec![base.clone()];
                if let Some(version) = &identity.version {
                    let version: String = version
                        .chars()
                        .map(|c| if c.is_ascii_alphanumeric() { c } else { '_' })
                        .collect();
                    candidates.push(format!("{base}_{version}"));
                }
                for n in 2..64 {
                    candidates.push(format!("{base}_{n}"));
                }
                Some(
                    candidates
                        .into_iter()
                        .find(|candidate| {
                            self.prefix_owners
                                .get(candidate)
                                .is_none_or(|owner| owner == &identity.entry)
                        })
                        .unwrap_or_else(|| format!("{base}_x")),
                )
            } else {
                None
            };
        // Closure23r2: a plain copy declaring a pinned
        // function name gets a unique pin suffix, so a
        // qualified reference reaches its overload alone
        // (`pick$pin$a`) while the plain name stays the
        // overload set across files.
        let pin_prefix = if prefix.is_none()
            && raw.as_ref().is_some_and(|raw| {
                raw.fn_decls
                    .iter()
                    .any(|name| self.pin_names.contains(name))
            }) {
            let base = identity.qualifier.clone();
            let mut candidates = vec![base.clone()];
            for n in 2..64 {
                candidates.push(format!("{base}_{n}"));
            }
            Some(
                candidates
                    .into_iter()
                    .find(|candidate| {
                        self.pin_prefix_owners
                            .get(candidate)
                            .is_none_or(|owner| owner == &identity.entry)
                    })
                    .unwrap_or_else(|| format!("{base}_x")),
            )
        } else {
            None
        };
        let export = match &raw {
            Some(raw) => self.export_info(identity, prefix.as_deref(), pin_prefix.as_deref(), raw),
            None => ExportInfo::default(),
        };
        self.assignment_stack.pop();
        if let Some(pin_prefix) = &pin_prefix {
            self.pin_prefix_owners
                .insert(pin_prefix.clone(), identity.entry.clone());
        }
        if let Some(prefix) = &prefix {
            self.prefix_owners
                .insert(prefix.clone(), identity.entry.clone());
        } else {
            for key in keys {
                self.plain_decl_keys
                    .entry(key)
                    .or_insert_with(|| identity.entry.clone());
            }
        }
        let assignment = PlainAssignment {
            group: identity.group.clone(),
            prefix,
            pin_prefix,
            export,
        };
        self.plain_assignments
            .insert(identity.entry.clone(), assignment.clone());
        assignment
    }

    /// Compute what one entry exposes to plain
    /// importers, given its assignment prefix.
    fn export_info(
        &mut self,
        identity: &ImportIdentity,
        prefix: Option<&str>,
        pin_prefix: Option<&str>,
        raw: &RawFile,
    ) -> ExportInfo {
        let parent = identity
            .entry
            .parent()
            .map(|p| p.to_path_buf())
            .unwrap_or_else(|| std::path::PathBuf::from("."));
        let pin_names = self.pin_names.clone();
        let own_target = |name: &str| match prefix {
            Some(prefix) => format!("{prefix}${name}"),
            // Closure23r2: a pinned function declaration
            // of a plain copy is renamed under its pin
            // suffix; every other declaration keeps the
            // plain name.
            None if pin_prefix.is_some()
                && raw.fn_decls.iter().any(|decl| decl == name)
                && pin_names.contains(name) =>
            {
                format!("{name}$pin${}", pin_prefix.unwrap())
            }
            None => name.to_string(),
        };
        let mut export = ExportInfo {
            own_decls: raw.decls.clone(),
            fn_decls: raw.fn_decls.clone(),
            decl_keys: raw.decl_keys.clone(),
            fn_providers: raw
                .decl_keys
                .iter()
                .filter_map(|key| {
                    let name =
                        fn_provider_name(key, |rest| raw.fn_decls.iter().any(|decl| decl == rest))?;
                    Some((name.to_string(), own_target(name), key.clone()))
                })
                .collect(),
            ..ExportInfo::default()
        };
        // Own declarations first: they win the plain
        // and qualified names over a re-export of the
        // same name.
        for decl in &raw.decls {
            export.decls.push((decl.clone(), own_target(decl)));
        }
        let mut provided: Vec<String> = Vec::new();
        let mut decl_rename: RenameMap = RenameMap::new();
        let mut macro_provided: Vec<String> = Vec::new();
        let mut reexport_macro_provided: Vec<String> = Vec::new();
        // Closure24: this file's defining scope for
        // macro bodies and contract clauses written
        // here: every plainly visible free-function
        // provider, every qualified import map, and
        // every macro invocation visible here (plain,
        // qualified, alias, renamed). Own macro
        // bodies and own contract seed clauses are
        // rewritten into this scope below, so they
        // bind the defining file's declarations
        // wherever they expand or are inherited.
        let mut visible_providers: Vec<(String, String, String)> = export.fn_providers.clone();
        let mut visible_alias_maps: Vec<(String, RenameMap)> = Vec::new();
        let mut macro_scope: Vec<(String, parser::MacroDecl)> = Vec::new();
        for import in &raw.imports {
            if import.cfg.as_deref().is_some_and(|cfg| !cfg_matches(cfg)) {
                continue;
            }
            // Closure24: a renamed re-export
            // (`pub import "x" { foo as bar }`) exposes
            // the selected declarations, macros and
            // seed under the renamed names, exactly as
            // a plain re-export exposes the original
            // names. The copy itself is a rich copy
            // (renamed at load); its final target is
            // the renamed name, the mangle-prefixed
            // renamed name when this entry mangles, or
            // a hidden name when the renamed function
            // name is pinned (so a plain reference to
            // it can resolve to this copy alone).
            if let ScannedKind::ReexportNames(names) = &import.kind {
                let Ok(inner_identity) = self.import_identity(&import.rel, &parent) else {
                    continue;
                };
                let inner_export = self.rich_export(&inner_identity);
                let mut map: RenameMap = RenameMap::new();
                let mut selected_macros: Vec<parser::MacroDecl> = Vec::new();
                for (name, renamed) in names {
                    let renamed = renamed.clone().unwrap_or_else(|| name.clone());
                    let is_fn = inner_export.fn_decls.contains(name);
                    let final_target = if let Some(prefix) = prefix {
                        format!("{prefix}${renamed}")
                    } else if is_fn
                        && pin_names.contains(&renamed)
                        && inner_export
                            .decls_all
                            .iter()
                            .filter(|(decl, _)| decl == name)
                            .count()
                            == 1
                    {
                        hidden_decl_name(&identity.entry, &renamed)
                    } else {
                        renamed.clone()
                    };
                    map.insert(name.clone(), final_target.clone());
                    if let Some((_, target)) =
                        inner_export.decls_all.iter().find(|(decl, _)| decl == name)
                    {
                        if !inner_export.own_collides(name, target) {
                            map.insert(target.clone(), final_target.clone());
                        }
                    }
                    if !export.decls_all.iter().any(|(decl, _)| decl == &renamed) {
                        export
                            .decls_all
                            .push((renamed.clone(), final_target.clone()));
                    }
                    if !export.decls.iter().any(|(decl, _)| decl == &renamed) {
                        export.decls.push((renamed.clone(), final_target.clone()));
                    }
                    if is_fn {
                        if !export.fn_decls.contains(&renamed) {
                            export.fn_decls.push(renamed.clone());
                        }
                        for key in &inner_export.decl_keys {
                            if let Some(key) = renamed_decl_key(key, name, &renamed) {
                                let provider = (renamed.clone(), final_target.clone(), key);
                                if !export.fn_providers.contains(&provider) {
                                    export.fn_providers.push(provider.clone());
                                }
                                if !visible_providers.contains(&provider) {
                                    visible_providers.push(provider);
                                }
                            }
                        }
                    }
                    for key in &inner_export.decl_keys {
                        if let Some(key) = renamed_decl_key(key, name, &renamed) {
                            if !export.decl_keys.contains(&key) {
                                export.decl_keys.push(key);
                            }
                        }
                    }
                    if let Some(m) = inner_export
                        .macros_plain
                        .iter()
                        .chain(inner_export.macros_reexport.iter())
                        .find(|m| &m.name == name)
                    {
                        let mut m = m.clone();
                        m.name = renamed.clone();
                        selected_macros.push(m);
                    }
                    if !provided.contains(&renamed) {
                        provided.push(renamed.clone());
                        if renamed != final_target && !final_target.contains("$pin$") {
                            decl_rename.insert(renamed.clone(), final_target.clone());
                        }
                    }
                }
                // Closure24: unselected declarations
                // of the copy load under deterministic
                // hidden names; a selected macro body
                // or contract clause referencing one
                // binds that name.
                for (original, target) in &inner_export.decls_all {
                    let hidden = hidden_names_copy_decl_name(
                        &identity.entry,
                        &inner_identity.entry,
                        names,
                        original,
                    );
                    map.entry(original.clone())
                        .or_insert_with(|| hidden.clone());
                    if !inner_export.own_collides(original, target) {
                        map.entry(target.clone()).or_insert(hidden);
                    }
                }
                for mut m in selected_macros {
                    let mut bound = m.params.clone();
                    rename_expr(&mut m.body, &map, &mut bound);
                    if !macro_scope.iter().any(|(name, _)| name == &m.name) {
                        macro_scope.push((m.name.clone(), m.clone()));
                    }
                    if !macro_provided.contains(&m.name) {
                        macro_provided.push(m.name.clone());
                        export.macros_plain.push(m.clone());
                    }
                    if !reexport_macro_provided.contains(&m.name) {
                        reexport_macro_provided.push(m.name.clone());
                        export.macros_reexport.push(m);
                    }
                }
                export
                    .seed
                    .merge_first(inner_export.seed.renamed(&map, true));
                continue;
            }
            // Closure24: alias and names imports are
            // not re-exported, but they are part of
            // this file's defining scope: a macro body
            // or contract clause written here may use
            // `alias::name`, a renamed names import,
            // or invoke an imported macro.
            if let ScannedKind::Alias(alias) | ScannedKind::ReexportAlias(alias) = &import.kind {
                let reexport_alias = matches!(import.kind, ScannedKind::ReexportAlias(_));
                let Ok(inner_identity) = self.import_identity(&import.rel, &parent) else {
                    continue;
                };
                let inner_export = self.rich_export(&inner_identity);
                let prefix = sanitize_ident(alias);
                let mut map: RenameMap = RenameMap::new();
                for (original, target) in &inner_export.decls_all {
                    map.insert(original.clone(), format!("{prefix}${original}"));
                    if !inner_export.own_collides(original, target) {
                        map.insert(target.clone(), format!("{prefix}${original}"));
                    }
                }
                let mut qualifiers = vec![alias.clone()];
                if prefix != *alias {
                    qualifiers.push(prefix.clone());
                }
                for qualifier in &qualifiers {
                    visible_alias_maps.push((
                        qualifier.clone(),
                        inner_export
                            .decls_all
                            .iter()
                            .map(|(original, _)| (original.clone(), format!("{prefix}${original}")))
                            .collect(),
                    ));
                    for m in &inner_export.macros_plain {
                        let invocation = format!("{qualifier}::{}", m.name);
                        if !macro_scope.iter().any(|(name, _)| name == &invocation) {
                            let mut m = m.clone();
                            let mut bound = m.params.clone();
                            rename_expr(&mut m.body, &map, &mut bound);
                            macro_scope.push((invocation, m));
                        }
                    }
                }
                if reexport_alias {
                    // Closure26: expose the qualifier
                    // itself to importers of this
                    // file. The copy loads under
                    // `prefix$original` (the rich
                    // alias copy this file loads), so
                    // the map names those final
                    // targets; macros carry bodies
                    // renamed to them, and the
                    // contract seed merges under the
                    // same owners. Plain names are
                    // not exposed.
                    let mut seed_map = map.clone();
                    for owner in inner_export.seed.owner_names() {
                        let original = owner.rsplit('$').next().unwrap_or(&owner).to_string();
                        seed_map
                            .entry(owner)
                            .or_insert_with(|| format!("{prefix}${original}"));
                    }
                    export
                        .seed
                        .merge_first(inner_export.seed.renamed(&seed_map, true));
                    let macros: Vec<parser::MacroDecl> = inner_export
                        .macros_plain
                        .iter()
                        .map(|m| {
                            let mut m = m.clone();
                            let mut bound = m.params.clone();
                            rename_expr(&mut m.body, &map, &mut bound);
                            m
                        })
                        .collect();
                    for qualifier in &qualifiers {
                        if !export
                            .alias_reexports
                            .iter()
                            .any(|(q, _, _)| q == qualifier)
                        {
                            export.alias_reexports.push((
                                qualifier.clone(),
                                inner_export
                                    .decls_all
                                    .iter()
                                    .map(|(original, _)| {
                                        (original.clone(), format!("{prefix}${original}"))
                                    })
                                    .collect(),
                                macros.clone(),
                            ));
                        }
                    }
                }
                continue;
            }
            if let ScannedKind::Names(names) = &import.kind {
                let Ok(inner_identity) = self.import_identity(&import.rel, &parent) else {
                    continue;
                };
                let inner_export = self.rich_export(&inner_identity);
                let mut map: RenameMap = RenameMap::new();
                for (name, renamed) in names {
                    let renamed = renamed.clone().unwrap_or_else(|| name.clone());
                    let is_fn = inner_export.fn_decls.contains(name);
                    let final_target = if is_fn
                        && pin_names.contains(&renamed)
                        && inner_export
                            .decls_all
                            .iter()
                            .filter(|(decl, _)| decl == name)
                            .count()
                            == 1
                    {
                        hidden_decl_name(&identity.entry, &renamed)
                    } else {
                        renamed.clone()
                    };
                    if is_fn {
                        for key in &inner_export.decl_keys {
                            if let Some(key) = renamed_decl_key(key, name, &renamed) {
                                let provider = (renamed.clone(), final_target.clone(), key);
                                if !visible_providers.contains(&provider) {
                                    visible_providers.push(provider);
                                }
                            }
                        }
                    }
                    map.insert(name.clone(), final_target.clone());
                    if let Some((_, target)) =
                        inner_export.decls_all.iter().find(|(decl, _)| decl == name)
                    {
                        if !inner_export.own_collides(name, target) {
                            map.insert(target.clone(), final_target);
                        }
                    }
                }
                for (original, target) in &inner_export.decls_all {
                    let hidden = hidden_names_copy_decl_name(
                        &identity.entry,
                        &inner_identity.entry,
                        names,
                        original,
                    );
                    map.entry(original.clone())
                        .or_insert_with(|| hidden.clone());
                    if !inner_export.own_collides(original, target) {
                        map.entry(target.clone()).or_insert(hidden);
                    }
                }
                for (name, renamed) in names {
                    let renamed = renamed.clone().unwrap_or_else(|| name.clone());
                    if let Some(m) = inner_export
                        .macros_plain
                        .iter()
                        .chain(inner_export.macros_reexport.iter())
                        .find(|m| &m.name == name)
                    {
                        if !macro_scope
                            .iter()
                            .any(|(invocation, _)| invocation == &renamed)
                        {
                            let mut m = m.clone();
                            let mut bound = m.params.clone();
                            rename_expr(&mut m.body, &map, &mut bound);
                            m.name = renamed.clone();
                            macro_scope.push((renamed, m));
                        }
                    }
                }
                continue;
            }
            if !matches!(import.kind, ScannedKind::Plain | ScannedKind::Reexport) {
                continue;
            }
            let Ok(inner_identity) = self.import_identity(&import.rel, &parent) else {
                continue;
            };
            let inner = self.assign_plain(&inner_identity);
            let inner_export = &inner.export;
            // This file's own unqualified references
            // bind the first plain import providing
            // each name; record that rename for macro
            // bodies and contract clauses written here.
            let qualifier = if inner_identity.qualifier_authored {
                inner_identity.qualifier.clone()
            } else {
                inner
                    .prefix
                    .clone()
                    .unwrap_or_else(|| inner_identity.qualifier.clone())
            };
            for (original, target) in &inner_export.decls {
                if !provided.contains(original) {
                    provided.push(original.clone());
                    // Closure23r2: a pinned target keeps
                    // plain-reference semantics in macro
                    // bodies and contract clauses (the
                    // plain name is the overload set);
                    // only a qualified reference pins.
                    if original != target && !target.contains("$pin$") {
                        decl_rename.insert(original.clone(), target.clone());
                    }
                }
                // `extends qualifier::Base` records the
                // parent as `qualifier$Base` in this
                // file's own seed; point it at the
                // actual target for downstream seeds.
                decl_rename
                    .entry(format!("{qualifier}${original}"))
                    .or_insert_with(|| target.clone());
                if !export.decls_all.iter().any(|(name, _)| name == original) {
                    export.decls_all.push((original.clone(), target.clone()));
                }
                if import.kind == ScannedKind::Reexport
                    && !export.decls.iter().any(|(name, _)| name == original)
                {
                    export.decls.push((original.clone(), target.clone()));
                    if inner_export.fn_decls.contains(original)
                        && !export.fn_decls.contains(original)
                    {
                        export.fn_decls.push(original.clone());
                    }
                }
            }
            for (original, target) in &inner_export.decls_all {
                if !export.decls_all.iter().any(|(name, _)| name == original) {
                    export.decls_all.push((original.clone(), target.clone()));
                }
            }
            // Closure24: every plainly visible
            // free-function provider, transitively.
            for provider in &inner_export.fn_providers {
                if !export.fn_providers.contains(provider) {
                    export.fn_providers.push(provider.clone());
                }
                if !visible_providers.contains(provider) {
                    visible_providers.push(provider.clone());
                }
            }
            {
                let mut qualifiers = vec![qualifier.clone()];
                if inner_identity.qualifier_raw != qualifier
                    && (inner_identity.qualifier_authored || qualifier == inner_identity.qualifier)
                {
                    qualifiers.push(inner_identity.qualifier_raw.clone());
                }
                for qualifier in &qualifiers {
                    visible_alias_maps.push((
                        qualifier.clone(),
                        inner_export
                            .decls_all
                            .iter()
                            .map(|(original, target)| (original.clone(), target.clone()))
                            .collect(),
                    ));
                    let mut qualified: Vec<&parser::MacroDecl> =
                        inner_export.macros_reexport.iter().collect();
                    for m in &inner_export.macros_plain {
                        if !qualified.iter().any(|q| q.name == m.name) {
                            qualified.push(m);
                        }
                    }
                    for m in qualified {
                        let invocation = format!("{qualifier}::{}", m.name);
                        if !macro_scope.iter().any(|(name, _)| name == &invocation) {
                            macro_scope.push((invocation, (*m).clone()));
                        }
                    }
                }
                for m in &inner_export.macros_plain {
                    if !macro_scope.iter().any(|(name, _)| name == &m.name) {
                        macro_scope.push((m.name.clone(), m.clone()));
                    }
                }
            }
            for m in &inner_export.macros_plain {
                if !macro_provided.contains(&m.name) {
                    macro_provided.push(m.name.clone());
                    export.macros_plain.push(m.clone());
                }
            }
            if import.kind == ScannedKind::Reexport {
                // Closure26: a plain re-export also
                // re-exports the inner file's alias
                // re-exports (first qualifier wins).
                for alias_reexport in &inner_export.alias_reexports {
                    if !export
                        .alias_reexports
                        .iter()
                        .any(|(q, _, _)| q == &alias_reexport.0)
                    {
                        export.alias_reexports.push(alias_reexport.clone());
                    }
                }
            }
            if import.kind == ScannedKind::Reexport {
                for m in &inner_export.macros_reexport {
                    if !reexport_macro_provided.contains(&m.name) {
                        reexport_macro_provided.push(m.name.clone());
                        export.macros_reexport.push(m.clone());
                    }
                }
            }
            export.seed.merge_first(inner_export.seed.clone());
        }
        for decl in &raw.decls {
            if !export.decls_all.iter().any(|(name, _)| name == decl) {
                export.decls_all.push((decl.clone(), own_target(decl)));
            }
        }
        // Own macros and contract seed, renamed to
        // final declaration names and scoped to this
        // file's defining scope (closure24): plain
        // references bind this file's visible
        // providers, qualified references bind the
        // import they name, and macro invocations
        // bind hidden siblings carried with the
        // macro. Wherever the macro expands or the
        // contract is inherited, it means what it
        // meant here.
        let mut own_map = decl_rename.clone();
        for decl in &raw.decls {
            let target = own_target(decl);
            if !target.contains("$pin$") {
                own_map.insert(decl.clone(), target);
            }
        }
        // Self-qualified references (`lib::helper`
        // inside lib) bind this file's declarations.
        visible_alias_maps.push((
            identity.qualifier.clone(),
            export
                .decls_all
                .iter()
                .map(|(original, target)| (original.clone(), target.clone()))
                .collect(),
        ));
        if identity.qualifier_raw != identity.qualifier {
            visible_alias_maps.push((
                identity.qualifier_raw.clone(),
                export
                    .decls_all
                    .iter()
                    .map(|(original, target)| (original.clone(), target.clone()))
                    .collect(),
            ));
        }
        let visible_providers = visible_fn_providers(&visible_providers);
        let scope_map: RenameMap = pin_names
            .iter()
            .filter_map(|name| {
                plain_scope_target(name, &visible_providers).map(|target| (name.clone(), target))
            })
            .collect();
        // Own macros win the plain invocation name
        // over an imported macro; the self-qualified
        // invocation is the own macro too.
        // Reflection lookups in a macro body bind
        // the final type name of this file's scope:
        // `helper::Box` and plain `Box` alike.
        let mut macro_map = own_map.clone();
        for (alias, map) in &visible_alias_maps {
            for (member, target) in map {
                macro_map
                    .entry(format!("{alias}${member}"))
                    .or_insert_with(|| target.clone());
            }
        }
        let mut own_macros: Vec<parser::MacroDecl> = Vec::new();
        for m in &raw.macros {
            let mut m = m.clone();
            let mut bound = m.params.clone();
            rename_expr(&mut m.body, &macro_map, &mut bound);
            for (alias, map) in &visible_alias_maps {
                rewrite_alias_expr(&mut m.body, alias, map);
            }
            if !scope_map.is_empty() {
                let mut bound = m.params.clone();
                visit_plain_refs_expr(&mut m.body, &mut bound, &mut |name| {
                    if let Some(target) = scope_map.get(name.as_str()) {
                        *name = target.clone();
                    }
                });
            }
            own_macros.push(m);
        }
        for m in &own_macros {
            match macro_scope.iter_mut().find(|(name, _)| name == &m.name) {
                Some((_, existing)) => *existing = m.clone(),
                None => macro_scope.push((m.name.clone(), m.clone())),
            }
            let qualified = format!("{}::{}", identity.qualifier, m.name);
            match macro_scope.iter_mut().find(|(name, _)| name == &qualified) {
                Some((_, existing)) => *existing = m.clone(),
                None => macro_scope.push((qualified, m.clone())),
            }
        }
        // Rewrite every own macro body's invocations
        // to hidden sibling names, then attach the
        // reachable closure. Imported scope macros
        // already carry their own closure; their
        // bodies are final in this program's names
        // (a rich/mangled copy rename rewrites them
        // through the copy map, hidden invocation
        // names excluded).
        let invocation_map: RenameMap = macro_scope
            .iter()
            .map(|(invocation, _)| {
                (
                    format!("$macro${invocation}"),
                    format!("$macro${}", hidden_macro_name(&identity.entry, invocation)),
                )
            })
            .collect();
        for m in &mut own_macros {
            let mut bound = m.params.clone();
            rename_expr(&mut m.body, &invocation_map, &mut bound);
        }
        // The scope entries for own macros must carry
        // the invocation-rewritten bodies too, so a
        // sibling reached through the closure expands
        // its own invocations hidden as well.
        for (invocation, decl) in &mut macro_scope {
            if let Some(own) = own_macros.iter().find(|m| {
                &m.name == invocation
                    || format!("{}::{}", identity.qualifier, m.name) == *invocation
            }) {
                decl.body = own.body.clone();
            }
        }
        let hidden_to_invocation: std::collections::HashMap<String, String> = macro_scope
            .iter()
            .map(|(invocation, _)| {
                (
                    hidden_macro_name(&identity.entry, invocation),
                    invocation.clone(),
                )
            })
            .collect();
        fn collect_closure(
            invocation: &str,
            entry: &std::path::Path,
            macro_scope: &[(String, parser::MacroDecl)],
            hidden_to_invocation: &std::collections::HashMap<String, String>,
            visited: &mut Vec<String>,
            out: &mut Vec<parser::MacroDecl>,
        ) {
            if visited.contains(&invocation.to_string()) {
                return;
            }
            visited.push(invocation.to_string());
            let Some((_, decl)) = macro_scope.iter().find(|(name, _)| name == invocation) else {
                return;
            };
            let decl = decl.clone();
            let mut hidden = decl.clone();
            hidden.name = hidden_macro_name(entry, invocation);
            hidden.hidden_siblings = Vec::new();
            if !out.iter().any(|existing| existing.name == hidden.name) {
                out.push(hidden);
            }
            for sibling in &decl.hidden_siblings {
                if !out.iter().any(|existing| existing.name == sibling.name) {
                    let mut sibling = sibling.clone();
                    sibling.hidden_siblings = Vec::new();
                    out.push(sibling);
                }
            }
            let mut invocations = Vec::new();
            collect_macro_invocations(&decl.body, &mut invocations);
            for hidden_name in invocations {
                if let Some(next) = hidden_to_invocation.get(&hidden_name) {
                    collect_closure(next, entry, macro_scope, hidden_to_invocation, visited, out);
                }
            }
        }
        for m in &mut own_macros {
            let mut invocations = Vec::new();
            collect_macro_invocations(&m.body, &mut invocations);
            let mut visited: Vec<String> = Vec::new();
            let mut closure: Vec<parser::MacroDecl> = Vec::new();
            for hidden_name in invocations {
                if let Some(invocation) = hidden_to_invocation.get(&hidden_name) {
                    collect_closure(
                        invocation,
                        &identity.entry,
                        &macro_scope,
                        &hidden_to_invocation,
                        &mut visited,
                        &mut closure,
                    );
                }
            }
            // Flatten: every sibling carries the whole
            // closure, so seeding any one of them
            // seeds them all.
            let base = closure.clone();
            for sibling in &mut closure {
                sibling.hidden_siblings = base.clone();
            }
            m.hidden_siblings = closure;
        }
        for m in own_macros {
            // Closure23: an own macro wins the plain
            // export over a re-exported macro of the
            // same name, but the re-exported macro
            // stays the qualified (`reexporter::m!`)
            // one, mirroring declarations.
            match export
                .macros_plain
                .iter_mut()
                .find(|existing| existing.name == m.name)
            {
                Some(existing) => *existing = m.clone(),
                None => export.macros_plain.push(m.clone()),
            }
            if !export
                .macros_reexport
                .iter()
                .any(|existing| existing.name == m.name)
            {
                export.macros_reexport.push(m.clone());
            }
        }
        // Own contract seed clauses, scoped the same
        // way (plain providers, qualified imports).
        // Macro invocations in a clause were expanded
        // when this file was parsed, in this file's
        // scope, so only references remain to bind.
        let mut own_seed = raw.seed.renamed(&own_map, false);
        own_seed.rewrite_clauses(&mut |clause, params| {
            for (alias, map) in &visible_alias_maps {
                rewrite_alias_expr(clause, alias, map);
            }
            if !scope_map.is_empty() {
                let mut bound: Vec<String> = params.to_vec();
                bound.push("self".to_string());
                bound.push("result".to_string());
                visit_plain_refs_expr(clause, &mut bound, &mut |name| {
                    if let Some(target) = scope_map.get(name.as_str()) {
                        *name = target.clone();
                    }
                });
            }
        });
        export.seed.merge_first(own_seed);
        export
    }

    /// The export of a rich (alias/names) import
    /// target, computed without letting its plain
    /// assignments leak into the surrounding program.
    fn rich_export(&mut self, identity: &ImportIdentity) -> ExportInfo {
        let snapshot = self.registry_snapshot();
        let export = self.assign_plain(identity).export;
        self.registry_restore(snapshot);
        export
    }

    /// Build one file's import bindings: contract and
    /// macro seeds for its parse, plain-binding
    /// renames and qualified maps for its own items.
    fn file_bindings(
        &mut self,
        canonical: &std::path::Path,
        toks: &[lexer::Token],
    ) -> FileBindings {
        let parent = canonical
            .parent()
            .map(|p| p.to_path_buf())
            .unwrap_or_else(|| std::path::PathBuf::from("."));
        let mut bindings = FileBindings {
            seed: parser::ContractSeed::default(),
            macros: Vec::new(),
            plain_imports: Vec::new(),
            alias_maps: Vec::new(),
            fn_providers: Vec::new(),
            unresolved_import: false,
            ambiguous_macros: Vec::new(),
        };
        // Closure23: this file's own top-level names
        // win the plain macro name over an imported
        // macro (which stays qualified).
        let own_names = scan_own_decl_names(toks);
        let mut provided_macros: Vec<String> = own_names.clone();
        let mut provided_macro_origins: Vec<(String, String)> = Vec::new();
        let mut seeded_macro_names: Vec<String> = Vec::new();
        let mut seed_macro = |bindings: &mut FileBindings, m: parser::MacroDecl| {
            // Closure24: seed the macro's hidden
            // sibling closure alongside it, so its
            // body expands in its defining scope
            // however it was imported.
            let siblings = m.hidden_siblings.clone();
            if !seeded_macro_names.contains(&m.name) {
                seeded_macro_names.push(m.name.clone());
                bindings.macros.push(m);
            }
            for sibling in siblings {
                if !seeded_macro_names.contains(&sibling.name) {
                    seeded_macro_names.push(sibling.name.clone());
                    bindings.macros.push(sibling);
                }
            }
        };
        for import in scan_imports(toks) {
            if import.cfg.as_deref().is_some_and(|cfg| !cfg_matches(cfg)) {
                continue;
            }
            let Ok(identity) = self.import_identity(&import.rel, &parent) else {
                bindings.unresolved_import = true;
                continue;
            };
            match &import.kind {
                ScannedKind::Plain | ScannedKind::Reexport => {
                    let assignment = self.assign_plain(&identity);
                    let export = &assignment.export;
                    let qualifier = if identity.qualifier_authored {
                        identity.qualifier.clone()
                    } else {
                        assignment
                            .prefix
                            .clone()
                            .unwrap_or_else(|| identity.qualifier.clone())
                    };
                    // Closure23: a hyphenated qualifier
                    // (`core-lib::name`) reaches the
                    // import alongside its sanitized
                    // form, unless a disambiguated
                    // prefix replaced the derived
                    // qualifier (then the hyphenated
                    // form would be ambiguous).
                    let mut qualifiers = vec![qualifier.clone()];
                    if identity.qualifier_raw != qualifier
                        && (identity.qualifier_authored || qualifier == identity.qualifier)
                    {
                        qualifiers.push(identity.qualifier_raw.clone());
                    }
                    // Contract seed in three owner views:
                    // final names, plain names (the
                    // first provider in this file binds
                    // them; merge_first keeps it), and
                    // `qualifier$` names for a subclass
                    // written `extends qualifier::Base`.
                    bindings.seed.merge_first(export.seed.clone());
                    let plain_view: RenameMap = export
                        .decls
                        .iter()
                        .filter(|(original, target)| original != target)
                        .map(|(original, target)| (target.clone(), original.clone()))
                        .collect();
                    if !plain_view.is_empty() {
                        bindings
                            .seed
                            .merge_first(export.seed.renamed_owners(&plain_view));
                    }
                    for qualifier in &qualifiers {
                        let qualifier_view: RenameMap = export
                            .decls
                            .iter()
                            .map(|(original, target)| {
                                (target.clone(), format!("{qualifier}${original}"))
                            })
                            .collect();
                        bindings
                            .seed
                            .merge_first(export.seed.renamed_owners(&qualifier_view));
                    }
                    // Macros: the first provider binds
                    // the plain name; every import also
                    // seeds `qualifier::name`, preferring
                    // the re-exported macro of that name.
                    let mut qualified: Vec<&parser::MacroDecl> =
                        export.macros_reexport.iter().collect();
                    for m in &export.macros_plain {
                        if !qualified.iter().any(|q| q.name == m.name) {
                            qualified.push(m);
                        }
                    }
                    let sibling_names: Vec<String> =
                        qualified.iter().map(|m| m.name.clone()).collect();
                    for m in &export.macros_plain {
                        if !provided_macros.contains(&m.name) {
                            provided_macros.push(m.name.clone());
                            provided_macro_origins.push((m.name.clone(), m.origin.clone()));
                            seed_macro(&mut bindings, m.clone());
                        } else if provided_macro_origins
                            .iter()
                            .any(|(name, origin)| name == &m.name && origin != &m.origin)
                            && !bindings.ambiguous_macros.contains(&m.name)
                        {
                            bindings.ambiguous_macros.push(m.name.clone());
                        }
                    }
                    for qualifier in &qualifiers {
                        for m in &qualified {
                            let mut m = (*m).clone();
                            let sibling_map: RenameMap = sibling_names
                                .iter()
                                .map(|name| {
                                    (
                                        format!("$macro${name}"),
                                        format!("$macro${qualifier}::{name}"),
                                    )
                                })
                                .collect();
                            let mut bound = m.params.clone();
                            rename_expr(&mut m.body, &sibling_map, &mut bound);
                            m.name = format!("{qualifier}::{}", m.name);
                            seed_macro(&mut bindings, m);
                        }
                        bindings.alias_maps.push((
                            qualifier.clone(),
                            export
                                .decls_all
                                .iter()
                                .map(|(original, target)| (original.clone(), target.clone()))
                                .collect(),
                        ));
                    }
                    for provider in &export.fn_providers {
                        if !bindings.fn_providers.contains(provider) {
                            bindings.fn_providers.push(provider.clone());
                        }
                    }
                    // Closure26: alias re-exports of
                    // this import are reachable here
                    // under their qualifier (macros
                    // seeded `qualifier::name` with
                    // sibling invocations qualified
                    // the same way); plain names are
                    // not brought in. The contract
                    // seed already merged above under
                    // the `alias$` owners.
                    for (alias, decls, macros) in &export.alias_reexports {
                        let sibling_names: Vec<String> =
                            macros.iter().map(|m| m.name.clone()).collect();
                        for m in macros {
                            let mut m = m.clone();
                            let sibling_map: RenameMap = sibling_names
                                .iter()
                                .map(|name| {
                                    (format!("$macro${name}"), format!("$macro${alias}::{name}"))
                                })
                                .collect();
                            let mut bound = m.params.clone();
                            rename_expr(&mut m.body, &sibling_map, &mut bound);
                            m.name = format!("{alias}::{}", m.name);
                            seed_macro(&mut bindings, m);
                        }
                        bindings
                            .alias_maps
                            .push((alias.clone(), decls.iter().cloned().collect()));
                    }
                    bindings.plain_imports.push((
                        export
                            .decls
                            .iter()
                            // Closure23r2: a pinned function
                            // target is not a plain-binding
                            // rename: the plain name stays
                            // the overload set across files,
                            // and only `qualifier::name`
                            // reaches the pinned declaration.
                            .filter(|(original, target)| {
                                original != target && !target.contains("$pin$")
                            })
                            .map(|(original, target)| (original.clone(), target.clone()))
                            .collect(),
                        export
                            .decls
                            .iter()
                            .map(|(original, _)| original.clone())
                            .collect(),
                    ));
                }
                ScannedKind::Alias(alias) | ScannedKind::ReexportAlias(alias) => {
                    // Closure23: a hyphenated alias
                    // (`as core-lib`) mangles under its
                    // sanitized form; both spellings
                    // reach the import qualified.
                    let prefix = sanitize_ident(alias);
                    let mut qualifiers = vec![alias.clone()];
                    if prefix != *alias {
                        qualifiers.push(prefix.clone());
                    }
                    let export = self.rich_export(&identity);
                    let mut map: RenameMap = RenameMap::new();
                    for (original, target) in &export.decls_all {
                        map.insert(original.clone(), format!("{prefix}${original}"));
                        if !export.own_collides(original, target) {
                            map.insert(target.clone(), format!("{prefix}${original}"));
                        }
                    }
                    for owner in export.seed.owner_names() {
                        let original = owner.rsplit('$').next().unwrap_or(&owner).to_string();
                        map.entry(owner)
                            .or_insert_with(|| format!("{prefix}${original}"));
                    }
                    bindings.seed.merge_first(export.seed.renamed(&map, true));
                    for qualifier in &qualifiers {
                        if *qualifier != prefix {
                            let raw_view: RenameMap = export
                                .decls_all
                                .iter()
                                .map(|(original, _)| {
                                    (
                                        format!("{prefix}${original}"),
                                        format!("{qualifier}${original}"),
                                    )
                                })
                                .collect();
                            bindings.seed.merge_first(
                                export.seed.renamed(&map, true).renamed_owners(&raw_view),
                            );
                        }
                    }
                    let sibling_names: Vec<String> =
                        export.macros_plain.iter().map(|m| m.name.clone()).collect();
                    for qualifier in &qualifiers {
                        for m in &export.macros_plain {
                            let mut m = m.clone();
                            let mut body_map = map.clone();
                            for name in &sibling_names {
                                body_map.insert(
                                    format!("$macro${name}"),
                                    format!("$macro${qualifier}::{name}"),
                                );
                            }
                            let mut bound = m.params.clone();
                            rename_expr(&mut m.body, &body_map, &mut bound);
                            m.name = format!("{qualifier}::{}", m.name);
                            seed_macro(&mut bindings, m);
                        }
                        // Closure28-c: chained qualifier
                        // through this rich import into
                        // its alias re-exports
                        // (`m::lib::helper`, type, const
                        // and macro): the rich copy
                        // renamed `lib$helper` to
                        // `m$lib$helper`, so the chained
                        // key names exactly that.
                        let mut alias_map: RenameMap = export
                            .decls_all
                            .iter()
                            .map(|(original, _)| (original.clone(), format!("{prefix}${original}")))
                            .collect();
                        for (alias2, decls2, macros2) in &export.alias_reexports {
                            for (original, target) in decls2 {
                                alias_map.insert(
                                    format!("{alias2}::{original}"),
                                    format!("{prefix}${target}"),
                                );
                            }
                            let sibling2: Vec<String> =
                                macros2.iter().map(|m| m.name.clone()).collect();
                            for m in macros2 {
                                let mut m = m.clone();
                                let mut body_map = map.clone();
                                for (_, target) in decls2 {
                                    body_map.insert(target.clone(), format!("{prefix}${target}"));
                                }
                                for name in &sibling2 {
                                    body_map.insert(
                                        format!("$macro${name}"),
                                        format!("$macro${qualifier}::{alias2}::{name}"),
                                    );
                                }
                                let mut bound = m.params.clone();
                                rename_expr(&mut m.body, &body_map, &mut bound);
                                m.name = format!("{qualifier}::{alias2}::{}", m.name);
                                seed_macro(&mut bindings, m);
                            }
                        }
                        bindings.alias_maps.push((qualifier.clone(), alias_map));
                    }
                }
                ScannedKind::Names(names) | ScannedKind::ReexportNames(names) => {
                    let export = self.rich_export(&identity);
                    let mut map: RenameMap = RenameMap::new();
                    for (name, renamed) in names {
                        let target_name = renamed.clone().unwrap_or_else(|| name.clone());
                        // Closure24: a selected function
                        // whose visible name is pinned
                        // loads under a hidden name, so a
                        // plain reference to it in this
                        // file resolves to this copy
                        // alone (see `hidden_decl_name`).
                        let is_fn = export.fn_decls.contains(name);
                        let final_target = if is_fn
                            && self.pin_names.contains(&target_name)
                            && export
                                .decls_all
                                .iter()
                                .filter(|(original, _)| original == name)
                                .count()
                                == 1
                        {
                            hidden_decl_name(canonical, &target_name)
                        } else {
                            target_name.clone()
                        };
                        if is_fn {
                            for key in &export.decl_keys {
                                if let Some(key) = renamed_decl_key(key, name, &target_name) {
                                    let provider = (target_name.clone(), final_target.clone(), key);
                                    if !bindings.fn_providers.contains(&provider) {
                                        bindings.fn_providers.push(provider);
                                    }
                                }
                            }
                        }
                        map.insert(name.clone(), final_target.clone());
                        if let Some((_, target)) = export
                            .decls_all
                            .iter()
                            .find(|(original, _)| original == name)
                        {
                            if !export.own_collides(name, target) {
                                map.insert(target.clone(), final_target);
                            }
                        }
                    }
                    // Closure24: unselected copy
                    // declarations bind deterministic
                    // hidden names (see
                    // `hidden_names_copy_decl_name`), so
                    // a selected macro body or contract
                    // clause referencing one resolves,
                    // and the seed is not dropped for
                    // mentioning it.
                    for (original, target) in &export.decls_all {
                        let hidden = hidden_names_copy_decl_name(
                            canonical,
                            &identity.entry,
                            names,
                            original,
                        );
                        map.entry(original.clone())
                            .or_insert_with(|| hidden.clone());
                        if !export.own_collides(original, target) {
                            map.entry(target.clone()).or_insert(hidden);
                        }
                    }
                    bindings.seed.merge_first(export.seed.renamed(&map, true));
                    for (name, renamed) in names {
                        let found = export
                            .macros_plain
                            .iter()
                            .chain(export.macros_reexport.iter())
                            .find(|m| &m.name == name);
                        if let Some(m) = found {
                            let mut m = m.clone();
                            let mut bound = m.params.clone();
                            rename_expr(&mut m.body, &map, &mut bound);
                            if let Some(renamed) = renamed {
                                m.name = renamed.clone();
                            }
                            if !provided_macros.contains(&m.name) {
                                provided_macros.push(m.name.clone());
                                seed_macro(&mut bindings, m);
                            }
                        }
                    }
                    bindings.plain_imports.push((
                        RenameMap::new(),
                        names
                            .iter()
                            .map(|(name, renamed)| renamed.clone().unwrap_or_else(|| name.clone()))
                            .collect(),
                    ));
                }
            }
        }
        bindings
    }

    /// Load one file and, recursively, its imports. `source` overrides
    /// the on-disk contents (the editor buffer for the root file in
    /// the LSP); imports always come from disk.
    fn load(
        &mut self,
        display: &str,
        canonical: &std::path::Path,
        source: Option<&str>,
    ) -> Result<Vec<ast::Item>, Vec<FileDiag>> {
        if self.done.contains(canonical) {
            return Ok(Vec::new());
        }
        let file_id = match self.file_ids.get(canonical) {
            Some(id) => *id,
            None => {
                let id = self.files.len();
                self.files.push(display.to_string());
                self.file_ids.insert(canonical.to_path_buf(), id);
                id
            }
        };
        let mut src = match source {
            Some(s) => s.to_string(),
            None => std::fs::read_to_string(canonical).map_err(|e| {
                vec![FileDiag::new(
                    display,
                    diag::Diagnostic::new(
                        diag::Span::new(1, 1),
                        "E101",
                        format!("cannot read {display}: {e}"),
                    ),
                )]
            })?,
        };
        // Closure23 round 2: automatic generated-output
        // include wiring. When this file is the entry
        // of a package declaring `[build] include =
        // ["generated.yev"]`, the generated files are
        // imported into the entry without the entry
        // naming them: one `import "generated:<file>";`
        // per include is appended in memory (appended,
        // not prepended, so the entry's own line
        // numbers do not move; the loader's import
        // scan, macro/contract seeds and plain bindings
        // all see the appended imports exactly as if
        // written). This applies however the entry is
        // loaded — the package's own build/test, or a
        // consumer importing the package — after the
        // build script has run. It never applies while
        // compiling a build script itself (the output
        // does not exist yet), and a manifest that
        // cannot be read injects nothing (the load
        // that needs the manifest reports it).
        if !build_script_build() {
            if let Some(parent) = canonical.parent() {
                if let Ok(Some(ctx)) = self.declared_context(parent) {
                    let entry_path = ctx.dir.join(&ctx.manifest.entry);
                    let is_entry = entry_path
                        .canonicalize()
                        .is_ok_and(|entry| entry == canonical);
                    if is_entry && !ctx.manifest.build_includes.is_empty() {
                        if !src.ends_with('\n') {
                            src.push('\n');
                        }
                        for include in &ctx.manifest.build_includes {
                            src.push_str(&format!("import \"generated:{include}\";\n"));
                        }
                    }
                }
            }
        }
        let toks = lexer::lex(&src).map_err(|errors| {
            errors
                .into_iter()
                .map(|d| FileDiag::new(display, d))
                .collect::<Vec<_>>()
        })?;
        // Contract/macro seeds from this file's
        // imports, assignment-aware (closure22), then
        // this file itself pre-parsed (when it mentions
        // contracts) so an ancestor declared later in
        // the same file is in the seed for the real
        // parse. Errors are ignored here; the real
        // parse below reports them.
        let bindings = self.file_bindings(canonical, &toks);
        let mut seed = bindings.seed.clone();
        if src.contains("requires")
            || src.contains("ensures")
            || src.contains("invariant")
            || src.contains("extends")
        {
            let mut pre_parser = parser::Parser::new(toks.clone());
            pre_parser.set_source_name(display);
            pre_parser.seed_contracts(&seed);
            pre_parser.seed_macros(bindings.macros.clone());
            if pre_parser.parse_program().is_ok() {
                seed.merge(pre_parser.own_contract_seed());
            }
        }
        let mut file_parser = parser::Parser::new(toks);
        file_parser.set_source_name(display);
        file_parser.seed_contracts(&seed);
        file_parser.seed_macros(bindings.macros.clone());
        let prog = file_parser
            .parse_program()
            .map_err(|e| vec![FileDiag::new(display, e)])?;
        // Closure23: own declarations colliding with a
        // plain import's force that import to mangle
        // on the restart pass.
        let own_keys = decl_keys(&prog.items, &file_parser.defined_macros());
        self.note_own_collisions(canonical, &own_keys);
        let parent = canonical
            .parent()
            .map(|p| p.to_path_buf())
            .unwrap_or_else(|| std::path::PathBuf::from("."));
        self.stack.push(canonical.to_path_buf());
        // Closure28-c: two different entries imported
        // under one alias whose members collide are
        // refused by name at the second import
        // (alias, colliding members, both imports,
        // remedy) instead of surfacing later as a
        // duplicate overload of the mangled
        // `lib$helper`. Same entry twice, and
        // disjoint members under one alias, keep
        // working as before.
        {
            let mut seen_alias: Vec<(String, std::path::PathBuf, String, Vec<String>)> = Vec::new();
            for item in &prog.items {
                let ast::Item::Import(rel, span, kind, cfg) = item else {
                    continue;
                };
                if cfg.as_deref().is_some_and(|cfg| !cfg_matches(cfg)) {
                    continue;
                }
                let alias = match kind {
                    ast::ImportKind::Alias(alias) | ast::ImportKind::ReexportAlias(alias) => {
                        alias.clone()
                    }
                    _ => continue,
                };
                let Ok(identity) = self.import_identity(rel, &parent) else {
                    continue;
                };
                let export = self.rich_export(&identity);
                let mut members: Vec<String> = export
                    .decls_all
                    .iter()
                    .map(|(original, _)| original.clone())
                    .collect();
                for m in &export.macros_plain {
                    if !members.contains(&m.name) {
                        members.push(m.name.clone());
                    }
                }
                if let Some((_, prev_entry, prev_rel, prev_members)) =
                    seen_alias.iter().find(|(a, _, _, _)| *a == alias)
                {
                    if *prev_entry != identity.entry {
                        let colliding: Vec<String> = members
                            .iter()
                            .filter(|m| prev_members.contains(m))
                            .cloned()
                            .collect();
                        if !colliding.is_empty() {
                            self.stack.pop();
                            return Err(vec![FileDiag::new(
                                display,
                                diag::Diagnostic::new(
                                    *span,
                                    "E101",
                                    format!(
                                        "alias `{alias}` imports two different files (`{prev_rel}` and `{rel}`) that both declare {}; `{alias}::{}` is ambiguous — rename one alias, as in `import \"{rel}\" as {alias}2;`",
                                        colliding
                                            .iter()
                                            .map(|m| format!("`{m}`"))
                                            .collect::<Vec<_>>()
                                            .join(", "),
                                        colliding[0]
                                    ),
                                ),
                            )]);
                        }
                    }
                } else {
                    seen_alias.push((alias, identity.entry, rel.clone(), members));
                }
            }
        }
        // Own items are collected apart from imported
        // ones (order preserved by slots) so this
        // file's plain-binding renames and qualified
        // maps rewrite only its own references.
        enum Slot {
            Imported(Vec<ast::Item>),
            Own(Box<ast::Item>),
        }
        let mut slots: Vec<Slot> = Vec::new();
        let mut result: Result<(), Vec<FileDiag>> = Ok(());
        for item in prog.items {
            match item {
                ast::Item::Import(rel, span, kind, cfg) => {
                    if let Some(cfg) = &cfg {
                        if !cfg_matches(cfg) {
                            continue;
                        }
                    }
                    match self.load_import_kind(&rel, span, display, canonical, &parent, &kind) {
                        Ok(sub) => slots.push(Slot::Imported(sub)),
                        Err(e) => {
                            result = Err(e);
                            break;
                        }
                    }
                }
                mut other => {
                    offset_item(&mut other, (file_id * LINE_OFFSET) as i64);
                    slots.push(Slot::Own(Box::new(other)));
                }
            }
        }
        self.stack.pop();
        result?;
        // Closure28-c: plain type/const/macro name
        // collisions no longer silently bind the
        // first provider. A plain reference in this
        // file to a name two plain imports provide
        // as different declarations (and this file
        // does not itself declare) is ambiguous and
        // refused by name, with the qualified /
        // renamed-import remedy. Free functions keep
        // overload-set semantics; an unreferenced
        // collision and a qualified reference are
        // untouched, as is a file importing only one
        // of the providers (its plain scope was
        // already exact).
        {
            let own_names: Vec<String> = slots
                .iter()
                .filter_map(|slot| match slot {
                    Slot::Own(item) => decl_name(item).or_else(|| match &**item {
                        ast::Item::Trait(t) => Some(t.name.clone()),
                        _ => None,
                    }),
                    Slot::Imported(_) => None,
                })
                .collect();
            let fn_names: std::collections::HashSet<&str> = bindings
                .fn_providers
                .iter()
                .map(|(name, _, _)| name.as_str())
                .collect();
            let mut providers_of: Vec<(String, Vec<String>)> = Vec::new();
            for (rename, decls) in &bindings.plain_imports {
                for decl in decls {
                    let target = rename.get(decl).cloned().unwrap_or_else(|| decl.clone());
                    match providers_of.iter_mut().find(|(name, _)| name == decl) {
                        Some((_, targets)) => {
                            if !targets.contains(&target) {
                                targets.push(target);
                            }
                        }
                        None => providers_of.push((decl.clone(), vec![target])),
                    }
                }
            }
            let mut ambiguous: Vec<String> = providers_of
                .into_iter()
                .filter(|(name, targets)| {
                    targets.len() > 1
                        && !own_names.contains(name)
                        && !fn_names.contains(name.as_str())
                })
                .map(|(name, _)| name)
                .collect();
            for name in &bindings.ambiguous_macros {
                if !own_names.contains(name) && !ambiguous.contains(name) {
                    ambiguous.push(name.clone());
                }
            }
            if !ambiguous.is_empty() {
                let own_items: Vec<ast::Item> = slots
                    .iter()
                    .filter_map(|slot| match slot {
                        Slot::Own(item) => Some((**item).clone()),
                        Slot::Imported(_) => None,
                    })
                    .collect();
                for name in &ambiguous {
                    let is_macro = bindings.ambiguous_macros.contains(name);
                    let referenced = if is_macro {
                        // Plain invocation `name!(` not
                        // preceded by `::`.
                        let needle = format!("{name}!(");
                        src.match_indices(&needle)
                            .any(|(at, _)| !src[..at].ends_with("::"))
                    } else {
                        // Probe rename: any written
                        // reference (type, const, struct
                        // literal, pattern) renames.
                        let mut probe = own_items.clone();
                        let map: RenameMap = [(name.clone(), "$ambiguous$probe".to_string())]
                            .into_iter()
                            .collect();
                        for item in &mut probe {
                            rename_item(item, &map);
                        }
                        format!("{probe:?}").contains("$ambiguous$probe")
                    };
                    if referenced {
                        // Span of the first written
                        // occurrence in this file.
                        let mut span = diag::Span::new(1, 1);
                        for (at, _) in src.match_indices(name.as_str()) {
                            let before_ok = at == 0
                                || !src[..at]
                                    .chars()
                                    .next_back()
                                    .is_some_and(|c| c.is_alphanumeric() || c == '_');
                            let after = at + name.len();
                            let after_ok = after >= src.len()
                                || !src[after..]
                                    .chars()
                                    .next()
                                    .is_some_and(|c| c.is_alphanumeric() || c == '_');
                            if before_ok && after_ok {
                                let line = src[..at].matches('\n').count() + 1;
                                let col =
                                    at - src[..at].rfind('\n').map(|n| n + 1).unwrap_or(0) + 1;
                                span = diag::Span::new(line, col);
                                break;
                            }
                        }
                        return Err(vec![FileDiag::new(
                            display,
                            diag::Diagnostic::new(
                                span,
                                "E101",
                                format!(
                                    "plain name `{name}` is ambiguous: more than one plain import of this file declares it, and the first provider no longer silently wins — use a qualified reference (`qualifier::{name}`), an alias import, or a names import with a rename (`import \"...\" {{ {name} as other }};`)"
                                ),
                            ),
                        )]);
                    }
                }
            }
        }
        // Closure23r2: record qualified function
        // references to a plain target in this file's
        // own items (and macro templates), for pin
        // discovery on the restart pass.
        {
            let own_items: Vec<ast::Item> = slots
                .iter()
                .filter_map(|slot| match slot {
                    Slot::Own(item) => Some((**item).clone()),
                    Slot::Imported(_) => None,
                })
                .collect();
            let macros = file_parser.defined_macros();
            scan_qualified_fn_refs(
                &own_items,
                &macros,
                &bindings.alias_maps,
                &mut self.qualified_fn_names,
            );
        }
        // Closure24: plain-reference scope. A plain
        // reference in this file resolves among
        // exactly the free-function providers visible
        // here: its own declarations plus its imports'
        // plainly visible providers. Record plain
        // references for pin discovery (a name the
        // merged program declares more than once
        // restarts the load pinned), and build the
        // scope rewrite for names already pinned.
        let is_root = self.root_entry.as_deref() == Some(canonical);
        let assignment_pin = self
            .plain_assignments
            .get(canonical)
            .and_then(|assignment| assignment.pin_prefix.clone());
        let mut providers: Vec<(String, String, String)> = Vec::new();
        {
            let own_items: Vec<ast::Item> = slots
                .iter()
                .filter_map(|slot| match slot {
                    Slot::Own(item) => Some((**item).clone()),
                    Slot::Imported(_) => None,
                })
                .collect();
            let own_fn_names: Vec<(String, String)> =
                decl_keys(&own_items, &file_parser.defined_macros())
                    .iter()
                    .filter_map(|key| {
                        let name = fn_provider_name(key, |rest| {
                            own_items.iter().any(
                                |item| matches!(item, ast::Item::Fn(decl) if decl.name == rest),
                            )
                        })?;
                        Some((name.to_string(), key.clone()))
                    })
                    .collect();
            for (name, key) in own_fn_names {
                // The root file has no plain
                // assignment: its own pinned
                // declaration loads under a hidden
                // name. A plain copy's own pinned
                // declaration carries its pin suffix.
                // Any other copy (mangled/rich) is
                // renamed by its caller, references
                // included, so the written name is
                // the target here.
                let target = if self.pin_names.contains(&name) && is_root {
                    hidden_decl_name(canonical, &name)
                } else if self.pin_names.contains(&name) {
                    match &assignment_pin {
                        Some(pin) => format!("{name}$pin${pin}"),
                        None => name.clone(),
                    }
                } else {
                    name.clone()
                };
                providers.push((name, target, key));
            }
            for provider in &bindings.fn_providers {
                if !providers.contains(provider) {
                    providers.push(provider.clone());
                }
            }
            providers = visible_fn_providers(&providers);
        }
        {
            let visible: std::collections::HashSet<String> =
                providers.iter().map(|(name, _, _)| name.clone()).collect();
            let mut own_items: Vec<ast::Item> = slots
                .iter()
                .filter_map(|slot| match slot {
                    Slot::Own(item) => Some((**item).clone()),
                    Slot::Imported(_) => None,
                })
                .collect();
            for item in &mut own_items {
                visit_plain_refs_item(item, &mut |name| {
                    if visible.contains(name.as_str()) {
                        self.plain_fn_names.insert(name.clone());
                    }
                });
            }
            // Macro templates defined here: their
            // plain references bind this file's
            // providers wherever they expand.
            for decl in file_parser.defined_macros() {
                let mut body = decl.body.clone();
                let mut bound = decl.params.clone();
                visit_plain_refs_expr(&mut body, &mut bound, &mut |name| {
                    if visible.contains(name.as_str()) {
                        self.plain_fn_names.insert(name.clone());
                    }
                });
            }
        }
        // Root own pinned declarations (and their
        // annotation records) load under the hidden
        // name the scope rewrite targets.
        if is_root && !self.pin_names.is_empty() {
            for slot in &mut slots {
                if let Slot::Own(item) = slot {
                    match &mut **item {
                        ast::Item::Fn(decl) if self.pin_names.contains(&decl.name) => {
                            decl.name = hidden_decl_name(canonical, &decl.name.clone());
                        }
                        ast::Item::Const(decl) if decl.name.starts_with("$meta$") => {
                            for kind in ["deprecated", "must_use", "allow_deprecated"] {
                                let prefix = format!("$meta${kind}$");
                                if let Some(key) = decl.name.clone().strip_prefix(&prefix) {
                                    if self.pin_names.contains(key) {
                                        decl.name =
                                            format!("{prefix}{}", hidden_decl_name(canonical, key));
                                    }
                                }
                            }
                        }
                        _ => {}
                    }
                }
            }
        }
        // Plain-binding renames in import order: a
        // name this file itself declares, or an
        // earlier import already provides, stays
        // bound as it is.
        let mut provided: Vec<String> = slots
            .iter()
            .filter_map(|slot| match slot {
                Slot::Own(item) => decl_name(item).or_else(|| match &**item {
                    ast::Item::Trait(t) => Some(t.name.clone()),
                    _ => None,
                }),
                Slot::Imported(_) => None,
            })
            .collect();
        for (rename, decls) in &bindings.plain_imports {
            let filtered: RenameMap = rename
                .iter()
                // Closure24: a pinned function name
                // is rewritten by the plain-scope
                // pass below, among all its visible
                // providers, not bound to the first
                // provider here.
                .filter(|(name, _)| !provided.contains(name) && !self.pin_names.contains(*name))
                .map(|(name, target)| (name.clone(), target.clone()))
                .collect();
            if !filtered.is_empty() {
                for slot in &mut slots {
                    if let Slot::Own(item) = slot {
                        rename_item(item, &filtered);
                    }
                }
            }
            for decl in decls {
                if !provided.contains(decl) {
                    provided.push(decl.clone());
                }
            }
        }
        for (alias, map) in &bindings.alias_maps {
            for slot in &mut slots {
                if let Slot::Own(item) = slot {
                    rewrite_alias_refs(std::slice::from_mut(item.as_mut()), alias, map);
                }
            }
        }
        // Closure24: rewrite plain references to
        // pinned names among this file's visible
        // providers alone (a single provider's final
        // declaration, or a scope-set name encoding
        // several). Qualified references were already
        // rewritten to their file's declaration
        // above and do not match the written name.
        if !self.pin_names.is_empty() {
            let scope_map: RenameMap = self
                .pin_names
                .iter()
                .filter_map(|name| {
                    plain_scope_target(name, &providers).map(|target| (name.clone(), target))
                })
                .collect();
            if !scope_map.is_empty() {
                for slot in &mut slots {
                    if let Slot::Own(item) = slot {
                        visit_plain_refs_item(item, &mut |name| {
                            if let Some(target) = scope_map.get(name.as_str()) {
                                *name = target.clone();
                            }
                        });
                    }
                }
            }
        }
        let mut items = Vec::new();
        for slot in slots {
            match slot {
                Slot::Imported(sub) => items.extend(sub),
                Slot::Own(item) => items.push(*item),
            }
        }
        self.done.insert(canonical.to_path_buf());
        Ok(items)
    }

    fn load_import_kind(
        &mut self,
        rel: &str,
        span: diag::Span,
        importer_display: &str,
        importer_entry: &std::path::Path,
        importer_dir: &std::path::Path,
        kind: &ast::ImportKind,
    ) -> Result<Vec<ast::Item>, Vec<FileDiag>> {
        let err = |msg: String| {
            vec![FileDiag::new(
                importer_display,
                diag::Diagnostic::new(span, "E101", msg),
            )]
        };
        let identity = self.import_identity(rel, importer_dir).map_err(err)?;
        if self.stack.contains(&identity.entry) {
            return Err(err(format!(
                "import cycle involving `{rel}` ({})",
                identity.display
            )));
        }
        let rich = matches!(
            kind,
            ast::ImportKind::Alias(_)
                | ast::ImportKind::ReexportAlias(_)
                | ast::ImportKind::Names(_)
                | ast::ImportKind::ReexportNames(_)
        );
        if rich {
            if let ast::ImportKind::Alias(alias) | ast::ImportKind::ReexportAlias(alias) = kind {
                let key = (identity.entry.clone(), sanitize_ident(alias));
                if self.alias_copies_loaded.contains(&key) {
                    return Ok(Vec::new());
                }
                self.alias_copies_loaded.insert(key);
            }
            // A rich subtree's declarations are all
            // renamed; neither its plain assignments
            // nor its files mark anything plain-loaded
            // outside it.
            let snapshot = self.registry_snapshot();
            let export = self.rich_export(&identity);
            let done_snapshot = self.done.clone();
            self.done.remove(&identity.entry);
            let loaded = self.load(&identity.display, &identity.entry, None);
            self.done = done_snapshot;
            self.registry_restore(snapshot);
            let mut items = loaded?;
            self.rich_import_counter += 1;
            let counter = self.rich_import_counter;
            let mut map: RenameMap = RenameMap::new();
            match kind {
                ast::ImportKind::Alias(alias) | ast::ImportKind::ReexportAlias(alias) => {
                    // Closure23: a hyphenated alias
                    // mangles under its sanitized form.
                    let alias = &sanitize_ident(alias);
                    for (original, target) in &export.decls_all {
                        map.insert(original.clone(), format!("{alias}${original}"));
                        if !export.own_collides(original, target) {
                            map.insert(target.clone(), format!("{alias}${original}"));
                        }
                    }
                    for item in &items {
                        if let Some(decl) = decl_name(item).or_else(|| match item {
                            ast::Item::Trait(t) => Some(t.name.clone()),
                            _ => None,
                        }) {
                            if !decl.starts_with('$') || hidden_decl_base(&decl).is_some() {
                                // Closure23r2: a pinned
                                // declaration renames to the
                                // alias form of its base name.
                                // Closure24: a hidden
                                // declaration likewise.
                                let base = decl
                                    .split_once("$pin$")
                                    .map(|(base, _)| base.to_string())
                                    .or_else(|| {
                                        hidden_decl_base(&decl).map(|base| base.to_string())
                                    })
                                    .unwrap_or_else(|| decl.clone());
                                map.entry(decl.clone())
                                    .or_insert_with(|| format!("{alias}${base}"));
                            }
                        }
                    }
                }
                ast::ImportKind::Names(names) | ast::ImportKind::ReexportNames(names) => {
                    for (name, alias) in names {
                        let is_trait = items
                            .iter()
                            .any(|i| matches!(i, ast::Item::Trait(t) if &t.name == name));
                        let is_macro = export
                            .macros_plain
                            .iter()
                            .chain(export.macros_reexport.iter())
                            .any(|m| &m.name == name);
                        if !export
                            .decls_all
                            .iter()
                            .any(|(original, _)| original == name)
                            && !is_trait
                            && !is_macro
                        {
                            return Err(err(format!("import `{rel}` has no declaration `{name}`")));
                        }
                        let target_name = alias.clone().unwrap_or_else(|| name.clone());
                        // Closure24: a selected pinned
                        // function loads under a hidden
                        // name (matching `file_bindings`
                        // and the export computation).
                        let final_target = if export.fn_decls.contains(name)
                            && self.pin_names.contains(&target_name)
                            && export
                                .decls_all
                                .iter()
                                .filter(|(original, _)| original == name)
                                .count()
                                == 1
                        {
                            hidden_decl_name(importer_entry, &target_name)
                        } else {
                            target_name.clone()
                        };
                        map.insert(name.clone(), final_target.clone());
                        if let Some((_, target)) = export
                            .decls_all
                            .iter()
                            .find(|(original, _)| original == name)
                        {
                            if !export.own_collides(name, target) {
                                map.insert(target.clone(), final_target);
                            }
                        }
                    }
                    for (original, target) in &export.decls_all {
                        // Closure24: unselected copy
                        // declarations load under the
                        // deterministic hidden name macro
                        // bodies and contract clauses
                        // bind (see
                        // `hidden_names_copy_decl_name`).
                        let hidden = hidden_names_copy_decl_name(
                            importer_entry,
                            &identity.entry,
                            names,
                            original,
                        );
                        map.entry(original.clone())
                            .or_insert_with(|| hidden.clone());
                        if !export.own_collides(original, target) {
                            map.entry(target.clone()).or_insert(hidden);
                        }
                    }
                    for item in &items {
                        if let Some(decl) = decl_name(item) {
                            if !decl.starts_with('$') || hidden_decl_base(&decl).is_some() {
                                let base = decl
                                    .split_once("$pin$")
                                    .map(|(base, _)| base.to_string())
                                    .or_else(|| {
                                        hidden_decl_base(&decl).map(|base| base.to_string())
                                    })
                                    .unwrap_or_else(|| decl.clone());
                                // A hidden declaration whose
                                // base name was selected
                                // renames to the selected
                                // target; otherwise it is an
                                // unselected copy declaration.
                                let renamed = map
                                    .get(&base)
                                    .cloned()
                                    .unwrap_or_else(|| format!("$import{counter}${base}"));
                                map.entry(decl.clone()).or_insert(renamed);
                            }
                        }
                    }
                }
                _ => unreachable!(),
            }
            // Identity entries need no rewriting.
            map.retain(|k, v| k != v);
            for item in &mut items {
                rename_item(item, &map);
            }
            return Ok(items);
        }
        // Plain / re-export: the assignment decided
        // plain vs mangled when this entry was first
        // plain-imported (in `file_bindings`, before
        // the importer was parsed).
        let assignment = self.assign_plain(&identity);
        match &assignment.prefix {
            None => {
                if self.done.contains(&identity.entry) {
                    return Ok(Vec::new());
                }
                let mut items = self.load(&identity.display, &identity.entry, None)?;
                // Closure23r2: rename this entry's own
                // pinned function declarations under
                // their pin suffix. Inner copies already
                // carry their own pinned/mangled/rich
                // names and are untouched; plain
                // references stay plain (the overload
                // set), qualified references were
                // rewritten to the pinned name through
                // the importer's alias map.
                if let Some(pin_prefix) = &assignment.pin_prefix {
                    let own_fns: Vec<String> = self
                        .raw_file(&identity.entry)
                        .map(|raw| raw.fn_decls.clone())
                        .unwrap_or_default();
                    for item in &mut items {
                        match item {
                            ast::Item::Fn(f)
                                if own_fns.contains(&f.name)
                                    && self.pin_names.contains(&f.name) =>
                            {
                                f.name = format!("{}$pin${pin_prefix}", f.name);
                            }
                            // Annotation records follow
                            // their pinned declaration, so
                            // enforcement selects the same
                            // overload the call selected.
                            ast::Item::Const(c) if c.name.starts_with("$meta$") => {
                                for kind in ["deprecated", "must_use", "allow_deprecated"] {
                                    let prefix = format!("$meta${kind}$");
                                    if let Some(key) = c.name.clone().strip_prefix(&prefix) {
                                        if own_fns.iter().any(|name| name == key)
                                            && self.pin_names.contains(key)
                                        {
                                            c.name = format!("{prefix}{key}$pin${pin_prefix}");
                                        }
                                    }
                                }
                            }
                            _ => {}
                        }
                    }
                }
                Ok(items)
            }
            Some(prefix) => {
                if self
                    .mangled_packages
                    .contains_key(&(identity.entry.clone(), prefix.clone()))
                {
                    // This mangled copy is already
                    // emitted; the importer's bindings
                    // still name it.
                    return Ok(Vec::new());
                }
                // The mangled subtree does not mark its
                // files plain-loaded (a later plain
                // import of a shared file still loads
                // it plainly), but the mangled copy
                // itself is remembered so a second
                // importer shares it.
                let done_snapshot = self.done.clone();
                self.done.remove(&identity.entry);
                let loaded = self.load(&identity.display, &identity.entry, None);
                self.done = done_snapshot;
                let mut items = loaded?;
                let raw_decls: Vec<String> = self
                    .raw_file(&identity.entry)
                    .map(|raw| raw.decls.clone())
                    .unwrap_or_default();
                // Rename this entry's own declarations
                // (and plain inner declarations not
                // re-exported) under the prefix.
                // Declarations already carrying a `$`
                // (an inner mangled copy) keep their
                // names: renaming them again would
                // produce a two-`$` symbol downstream
                // owner/method decoding misbinds, and
                // the inner copy is shared. A
                // re-exported plain declaration also
                // keeps its plain name: the export
                // target names that shared plain copy.
                let reexport_targets: Vec<String> = assignment
                    .export
                    .decls
                    .iter()
                    .filter(|(original, _)| !raw_decls.contains(original))
                    .map(|(_, target)| target.clone())
                    .collect();
                let mut map: RenameMap = RenameMap::new();
                for item in &items {
                    let decl = decl_name(item).or_else(|| match item {
                        ast::Item::Trait(t) => Some(t.name.clone()),
                        _ => None,
                    });
                    if let Some(decl) = decl {
                        if !decl.contains('$') && !reexport_targets.contains(&decl) {
                            map.insert(decl.clone(), format!("{prefix}${decl}"));
                        } else if let Some(base) = hidden_decl_base(&decl) {
                            // Closure24: a hidden
                            // declaration in a mangled copy
                            // renames under the prefix by
                            // its base name, unless the
                            // export target is the hidden
                            // name itself.
                            if !reexport_targets.contains(&decl) {
                                map.insert(decl.clone(), format!("{prefix}${base}"));
                                map.entry(base.to_string())
                                    .or_insert_with(|| format!("{prefix}${base}"));
                            }
                        } else if let Some((base, _)) = decl.split_once("$pin$") {
                            // Closure23r2: a pinned inner
                            // declaration (and plain
                            // references to its base name
                            // in this subtree) renames
                            // under the mangle prefix,
                            // unless it is a re-exported
                            // shared plain copy.
                            if !reexport_targets.contains(&decl) {
                                map.insert(decl.clone(), format!("{prefix}${base}"));
                                map.entry(base.to_string())
                                    .or_insert_with(|| format!("{prefix}${base}"));
                            }
                        }
                    }
                }
                for item in &mut items {
                    rename_item(item, &map);
                }
                self.mangled_packages
                    .insert((identity.entry.clone(), prefix.clone()), map);
                Ok(items)
            }
        }
    }
}

/// Absolute, lexically normalized path (for a root file that may not
/// exist on disk, e.g. an unsaved editor buffer).
fn absolute_normalized(path: &std::path::Path) -> std::path::PathBuf {
    let abs = if path.is_absolute() {
        path.to_path_buf()
    } else {
        std::env::current_dir()
            .unwrap_or_else(|_| std::path::PathBuf::from("."))
            .join(path)
    };
    let mut out = std::path::PathBuf::new();
    for comp in abs.components() {
        match comp {
            std::path::Component::ParentDir => {
                out.pop();
            }
            std::path::Component::CurDir => {}
            other => out.push(other.as_os_str()),
        }
    }
    out
}

/// Parse + check `src` as the contents of `path`. The given source is
/// always used for the root file (never re-read from disk), so LSP
/// diagnostics reflect the editor buffer; imports load from disk
/// relative to `path`. With `require_main` false (doc/lint/publish),
/// a library without `fn main` is accepted.
fn frontend_opts(path: &str, src: &str, require_main: bool) -> Result<Frontend, Vec<FileDiag>> {
    frontend_opts_preferred(path, src, require_main, &[])
}

/// As `frontend_opts`, with dependency-graph-chosen package
/// versions the loader must use verbatim.
fn frontend_opts_preferred(
    path: &str,
    src: &str,
    require_main: bool,
    preferred: &[tools::ResolvedPackage],
) -> Result<Frontend, Vec<FileDiag>> {
    let root = std::path::Path::new(path);
    let canonical = root
        .canonicalize()
        .unwrap_or_else(|_| absolute_normalized(root));
    // Closure21: a test build's full-graph resolution
    // (set by `cmd_test`) applies when the caller did
    // not pass its own preferred set.
    let test_preferred;
    let preferred = if preferred.is_empty() && test_build() {
        test_preferred = TEST_PREFERRED.with(|cell| cell.borrow().clone());
        &test_preferred
    } else {
        preferred
    };
    // Closure23: own-declaration collisions with a
    // plain import are only known once the importing
    // file is harvested, after its imports were
    // assigned. Restart the load with the colliding
    // entries forced to mangle (the own declaration
    // keeps the plain name, the import is reached
    // qualified); each restart forces at least one
    // more entry, so this terminates.
    let mut forced_mangle: std::collections::HashSet<std::path::PathBuf> =
        std::collections::HashSet::new();
    // Closure23r2: qualified overload pinning, learned
    // the same way: a qualified reference to a plain
    // function name that the merged program declares
    // more than once restarts the load with that name
    // pinned, so `qualifier::name` reaches its file's
    // overload alone while the plain name stays the
    // overload set. Each restart pins at least one
    // more name, so this terminates.
    let mut pin_names: std::collections::HashSet<String> = std::collections::HashSet::new();
    let (loader, mut items) = loop {
        let mut loader = Loader::new();
        loader.root_entry = Some(canonical.clone());
        loader.forced_mangle = forced_mangle.clone();
        loader.pin_names = pin_names.clone();
        loader.graph_resolved = !preferred.is_empty()
            || (test_build() && TEST_GRAPH_RESOLVED.with(|flag| flag.get()))
            || build_script_build();
        for pkg in preferred {
            loader.preferred.entry(pkg.name.clone()).or_default().push((
                pkg.version.clone(),
                if pkg.local {
                    Some(pkg.dir.clone())
                } else {
                    None
                },
            ));
        }
        let loaded = loader.load(path, &canonical, Some(src));
        let newly_discovered: Vec<std::path::PathBuf> = loader
            .discovered_mangle
            .difference(&forced_mangle)
            .cloned()
            .collect();
        let newly_pinned: Vec<String> = match &loaded {
            Ok(items) => {
                // Closure24: qualified references and
                // plain references alike pin a name
                // the merged program declares more
                // than once (plain copies, pinned
                // copies and hidden renamed copies
                // all count as declarations of it).
                let decl_count = |name: &str| {
                    items
                        .iter()
                        .filter(|item| match item {
                            ast::Item::Fn(f) => {
                                f.name == name
                                    || f.name.starts_with(&format!("{name}$pin$"))
                                    || hidden_decl_base(&f.name) == Some(name)
                            }
                            _ => false,
                        })
                        .count()
                };
                loader
                    .qualified_fn_names
                    .iter()
                    .chain(loader.plain_fn_names.iter())
                    .filter(|name| !pin_names.contains(*name) && decl_count(name) > 1)
                    .cloned()
                    .collect::<std::collections::HashSet<String>>()
                    .into_iter()
                    .collect()
            }
            Err(_) => Vec::new(),
        };
        // Closure28-c: no restart cap. Every restart
        // strictly grows forced_mangle/pin_names (the
        // newly sets are differences / not-yet-pinned
        // filters), and both are bounded by the finite
        // entries and referenced names of the program,
        // so the loop terminates without a cap that
        // left late-learned names unpinned.
        if newly_discovered.is_empty() && newly_pinned.is_empty() {
            break (loader, loaded?);
        }
        forced_mangle.extend(newly_discovered);
        pin_names.extend(newly_pinned);
    };
    // Closure55-a: a trait default method is synthesized
    // into impls that omit it; per-file expansion covers
    // a trait and impl in one file, this merged pass
    // covers the pair split across files (idempotent).
    // It runs before imported-default resolution so a
    // synthesized body can use imported defaults too.
    if let Err(mut d) = parser::synthesize_trait_defaults(&mut items, path) {
        let (idx, real_line) = decode_line(d.span.line);
        d.span.line = real_line.max(1);
        let file = loader
            .files
            .get(idx)
            .cloned()
            .unwrap_or_else(|| path.to_string());
        return Err(vec![FileDiag::new(&file, d)]);
    }
    // Omitted default arguments in calls to imported free
    // functions (e.g. `assert(cond)` from std/core.yev) can
    // only be resolved once the imports are merged.
    if let Err(mut d) = parser::resolve_imported_defaults(&mut items) {
        let (idx, real_line) = decode_line(d.span.line);
        d.span.line = real_line.max(1);
        let file = loader
            .files
            .get(idx)
            .cloned()
            .unwrap_or_else(|| path.to_string());
        return Err(vec![FileDiag::new(&file, d)]);
    }
    let prog = ast::Program {
        items,
        meta_expanded: false,
    };
    let mut checker = checker::Checker::new();
    let errors: Vec<FileDiag> = checker
        .check_program(&prog)
        .into_iter()
        .filter(|d| require_main || d.code != "E301")
        .map(|mut d| {
            let (idx, real_line) = decode_line(d.span.line);
            d.span.line = real_line.max(1);
            let file = loader
                .files
                .get(idx)
                .cloned()
                .unwrap_or_else(|| path.to_string());
            FileDiag::new(&file, d)
        })
        .collect();
    if errors.is_empty() {
        Ok(Frontend {
            prog,
            checker,
            files: loader.files,
            packages: loader.packages,
        })
    } else {
        Err(errors)
    }
}

fn frontend(path: &str, src: &str) -> Result<Frontend, Vec<FileDiag>> {
    frontend_opts(path, src, true)
}

/// Diagnostics for `src` as `path`, each with its file (the root or
/// an imported file). Used by the LSP.
fn check_source_files(path: &str, src: &str) -> Vec<FileDiag> {
    match frontend(path, src) {
        Ok(_) => Vec::new(),
        Err(e) => e,
    }
}

#[cfg(test)]
fn check_source(path: &str, src: &str) -> Vec<diag::Diagnostic> {
    check_source_files(path, src)
        .into_iter()
        .map(|fd| fd.diag)
        .collect()
}

fn print_errors(errors: &[FileDiag]) {
    for d in errors {
        eprintln!("{}", d.render());
    }
}

fn usage_text() -> String {
    format!(
        "yevc {VERSION} (YEV Stage 0 compiler)\n\
         usage:\n\
         \x20 yevc check <file.yev> [--contracts=<level>] [--prove-contracts] [--allow-build-scripts]\n\
         \x20 yevc emit-yir <file.yev> [--opt]\n\
         \x20 yevc emit-asm <file.yev> [--opt]\n\
         \x20 yevc emit-asm-aarch64 <file.yev> [--opt]\n\
         \x20 yevc build <file.yev> -o <output> [--opt] [--opt-stats] [--mode=debug|release|profile|sanitized|reproducible] [--lto] [--pgo=<profile.json>] [--size] [--debug-info] [--strip] [--linker=cc] [--debug-map] [--contracts=<level>]\n\
         \x20 yevc disasm <executable> [--check]\n\
         \x20 yevc assemble <file.s> -o <output> [--entry <label>]\n\
         \x20 yevc build <project-dir> [--locked] [--offline] [--frozen] [--features <a,b>] [--no-default-features] [--allow-build-scripts]\n\
         \x20 yevc new <name>\n\
         \x20 yevc init [dir] [--name <name>]\n\
         \x20 yevc run [<file.yev|project-dir>] [--locked] [--offline] [--frozen] [--features <a,b>] [--no-default-features] [--allow-build-scripts] [-- args...]\n\
         \x20 yevc remove [<project-dir>] <name> [--dev|--build]\n\
         \x20 yevc update [<project-dir>] [<name>]\n\
         \x20 yevc outdated [<project-dir>] [--json]\n\
         \x20 yevc vendor [<project-dir>] [--out <dir>]\n\
         \x20 yevc lock [<project-dir>] [--check] [--features <a,b>] [--no-default-features]\n\
         \x20 yevc package [<project-dir>] [-o <archive.tar>] [--sign-key <file>]\n\
         \x20 yevc clean [<project-dir>] [--dry-run]\n\
         \x20 yevc doctor [<project-dir>] [--json]\n\
         \x20 yevc inspect [<project-dir|package-dir|file.yev>] [--json]\n\
         \x20 yevc generate <module|test|example> <name> [<project-dir>]\n\
         \x20 yevc sign <package-dir|project-dir|file> --key <file>\n\
         \x20 yevc fmt <file.yev> [--check | -w]\n\
         \x20 yevc lint <file.yev> [--allow-build-scripts]\n\
         \x20 yevc doc <file.yev> [--allow-build-scripts]\n\
         \x20 yevc test <project-dir> [--coverage] [--coverage-imports] [--coverage-json] [--coverage-lcov <path>] [--filter <substr>] [--exact] [--list] [--junit <path>] [--timeout-ms <ms>] [--locked] [--offline] [--frozen] [--features <a,b>] [--no-default-features] [--allow-build-scripts]\n\
         \x20 yevc publish <project-dir> <registry-dir> [--sign-key <file>]\n\
         \x20 yevc publish <project-dir> https://<registry-host> --sign-key <file>\n\
         \x20 yevc yank <name> <version> <registry-dir|https://<registry-host>>\n\
         \x20 yevc unyank <name> <version> <registry-dir|https://<registry-host>>\n\
         \x20 yevc registry serve <registry-dir> --port <n> --cert <chain.pem> --key <key.pem> [--max-requests <n>]\n\
         \x20 yevc registry token add <registry-dir> --owner <name>\n\
         \x20 yevc registry token list <registry-dir>\n\
         \x20 yevc registry token revoke <registry-dir> --owner <name> [--id <prefix>]\n\
         \x20 yevc registry audit <registry-dir>\n\
         \x20 yevc registry owner add|remove|transfer <dir|https://…> <package> <owner>\n\
         \x20 yevc registry rotate-signer <dir|https://…> <package> --old-key <f> --new-key <f>\n\
         \x20 yevc registry channel <https://…> <package> <version> <stable|beta|nightly|none>\n\
         \x20 yevc registry advisory <https://…> <package> <version> <id> <severity> <summary> [fixed_in]\n\
         \x20 yevc registry search <dir|https://…> [query]\n\
         \x20 yevc registry audit-head <registry-dir>\n\
         \x20 yevc registry block|unblock <registry-dir> <package>\n\
         \x20 yevc registry blocked <registry-dir>\n\
         \x20 yevc registry account signup <https://…> <username> <email>\n\
         \x20 yevc registry account verify|login|password-reset <https://…> <username>\n\
         \x20 yevc registry witness-init <registry-dir>\n\
         \x20 yevc registry checkpoint <registry-dir|https://…>\n\
         \x20 yevc registry witness <https://…> --key <witness.yevkey> [--name <name>]\n\
         \x20 yevc add <project-dir> [<name> [<requirement>]] [--dev|--build] [--optional] [--features <a,b>] [--no-default-features] [--path <dir>] [--rename <alias>] [--package <real>] [--target <target>]\n\
         \x20 yevc keygen <key-file>\n\
         \x20 yevc verify <package-dir>\n\
         \x20 yevc sbom <project-dir> [--format cyclonedx|spdx] [-o <file>]\n\
         \x20 yevc audit <project-dir> [--json]\n\
         \x20 yevc plugin-run <plugin.yev> --capability <cap> [--input <s>] [--permissions a,b] [--timeout-ms <ms>] [--host-abi <n>] [--work-dir <dir>]\n\
         \x20 yevc bench <file.yev|project-dir> [--runs N] [--warmup N] [--opt] [--json] [-- args...]\n\
         \x20 yevc trace <file.yev> [--fn <name>] [--all] [--json] [-- args...]\n\
         \x20 yevc profile <file.yev> [--fn <name>] [--all] [--json] [-- args...]\n\
         \x20 yevc debug <file.yev> [--break <fn|line>]... [--all] [-- args...]\n\
         \x20 yevc dap <file.yev> [--all] [--listen 127.0.0.1:<port>] [-- args...]\n\
         \x20 yevc debug-native <executable> [--break <symbol>]... [--attach <pid>] [-- args...]\n\
         \x20 yevc debug-native --core <core-file> [<executable>]\n\
         \x20 yevc mobile init <dir> --name <app name> --id <com.example.app> [--platforms android,ios] [--permission camera=\"reason\"]\n\
         \x20 yevc mobile check <dir> [--json]\n\
         \x20 yevc mobile build <dir> [--out <dir>] [--version-code N] [--keystore <path>] [--no-aab]\n\
         \x20 yevc mobile privacy <dir> [--json] [--out <dir>]\n\
         \x20 yevc mobile release <dir> [--json] [--out <dir>]\n\
         \x20 yevc mobile android <dir>\n\
         \x20 yevc mobile ios <dir>\n\
         \x20 yevc lsp\n\
         signing: publish --sign-key (or YEV_SIGNING_KEY_FILE) Ed25519-signs;\n\
         \x20 consumers verify signatures automatically; YEV_REQUIRE_SIGNATURE=1\n\
         \x20 refuses unsigned packages, YEV_TRUSTED_PUBLIC_KEYS=<hex>[,...] pins signers\n\
         registry: https publish/yank need YEV_REGISTRY_TOKEN (never a flag);\n\
         \x20 account passwords/tokens ride YEV_REGISTRY_PASSWORD /\n\
         \x20 YEV_REGISTRY_ACCOUNT_TOKEN / YEV_REGISTRY_TOTP (never flags);\n\
         \x20 https fetch/publish verify certificates against YEV_REGISTRY_CA_FILE\n\
         \x20 or the system CA bundle (no skip-verify); YEV_ALLOW_YANKED=1 resolves\n\
         \x20 yanked versions only to reproduce an existing lockfile\n\
         build scripts: [package] build = \"build.yev\" (or [build] script / [scripts] build) runs\n\
         \x20 only with --allow-build-scripts (or YEV_ALLOW_BUILD_SCRIPTS=1), cleared env,\n\
         \x20 output in build/build-out/<name>-<version> ($YEV_BUILD_OUT_DIR), in an OS sandbox\n\
         \x20 where available (Linux Landlock/seccomp/namespaces, probed and reported);\n\
         \x20 [build] permissions gates network/storage-read/env/clock builtins (default\n\
         \x20 log + storage-write); [build] include = [\"generated.yev\"] wires generated\n\
         \x20 output into the entry; import \"generated:generated.yev\"; names it anywhere\n\
         \x20 yevc --help | --version\n\
         contracts: --contracts=off|pre|ensure|invariant|all (default all, or YEV_CONTRACTS)\n\
         exit codes: 0 success, 1 compile/test/lint/format errors, 2 usage or I/O errors\n"
    )
}

fn usage_error(msg: &str) -> ExitCode {
    eprintln!("yevc: {msg}");
    eprint!("{}", usage_text());
    ExitCode::from(2)
}

fn read_source(path: &str) -> Result<String, ExitCode> {
    if std::path::Path::new(path).is_dir() {
        eprintln!("yevc: {path} is a directory, not a .yev file");
        return Err(ExitCode::from(2));
    }
    std::fs::read_to_string(path).map_err(|e| {
        eprintln!("yevc: cannot read {path}: {e}");
        ExitCode::from(2)
    })
}

fn main() -> ExitCode {
    // Deep recursive descent / codegen on large programs (e.g. the
    // Android app with embedded font data) overflows the default
    // 8 MiB main-thread stack in debug builds; run on a big stack.
    match std::thread::Builder::new()
        .name("yevc-main".to_string())
        .stack_size(512 * 1024 * 1024)
        .spawn(real_main)
    {
        Ok(handle) => handle.join().unwrap_or(ExitCode::FAILURE),
        Err(_) => real_main(),
    }
}

fn real_main() -> ExitCode {
    let args: Vec<String> = std::env::args().collect();
    let Some(cmd) = args.get(1).map(|s| s.as_str()) else {
        return usage_error("no command given");
    };
    match cmd {
        "--help" | "-h" | "help" => {
            if args.len() > 2 {
                return usage_error("--help takes no arguments");
            }
            print!("{}", usage_text());
            return ExitCode::SUCCESS;
        }
        "--version" | "-V" | "version" => {
            if args.len() > 2 {
                return usage_error("--version takes no arguments");
            }
            println!("yevc {VERSION}");
            return ExitCode::SUCCESS;
        }
        // Closure23 round 2: throwaway child that
        // reports which OS sandbox layers this machine
        // offers for build scripts (see
        // `build_sandbox_caps`). Not a user command.
        "__build-sandbox-probe" => {
            let caps = build_sandbox_linux::probe();
            println!(
                "landlock={} landlock_known={} seccomp={} namespaces={} platform={} applied={}",
                caps.landlock_abi,
                LANDLOCK_KNOWN_ABI,
                caps.seccomp as u8,
                caps.namespaces as u8,
                std::env::consts::OS,
                sandbox_plan_for(std::env::consts::OS, caps).applied
            );
            return ExitCode::SUCCESS;
        }
        // Closure24: the per-platform build-script
        // sandbox decision, by name (see
        // `sandbox_plan_for`). Not a user command; the
        // check script and `yevc audit`/`doctor`
        // reporting read the same decision text.
        "__build-sandbox-plan" => {
            let platform = args
                .get(2)
                .map(|s| s.as_str())
                .unwrap_or(std::env::consts::OS);
            let caps = if platform == std::env::consts::OS {
                build_sandbox_caps()
            } else {
                BuildSandboxCaps::default()
            };
            let plan = sandbox_plan_for(platform, caps);
            println!("platform={}", plan.platform);
            println!("applied={}", plan.applied);
            println!("decision={}", plan.decision);
            match platform {
                "macos" => print!(
                    "{}",
                    macos_seatbelt_profile(
                        std::path::Path::new("<out-dir>"),
                        std::path::Path::new("<script-binary>"),
                        &[std::path::PathBuf::from("<package-tree>")],
                        false,
                    )
                ),
                "windows" => println!("{}", windows_job_plan(60_000, false)),
                _ => {}
            }
            return ExitCode::SUCCESS;
        }
        "lsp" => {
            if args.len() > 2 {
                return usage_error("lsp takes no arguments");
            }
            return lsp::run();
        }
        _ => {}
    }
    // Contract checking level for this build: `--contracts=<level>`
    // (or `--contracts <level>`) anywhere before a `--` separator,
    // else `YEV_CONTRACTS`, else `all`. The flag is stripped here
    // so every subcommand sees its historical argument shape;
    // arguments after `--` belong to the program being run.
    let mut filtered: Vec<String> = Vec::new();
    let mut contracts_flag: Option<String> = None;
    let mut prove_contracts = false;
    {
        let raw = &args[2..];
        let mut i = 0;
        let mut seen_separator = false;
        while i < raw.len() {
            let a = &raw[i];
            if seen_separator {
                filtered.push(a.clone());
            } else if a == "--" {
                seen_separator = true;
                filtered.push(a.clone());
            } else if a == "--prove-contracts" {
                prove_contracts = true;
            } else if let Some(level) = a.strip_prefix("--contracts=") {
                contracts_flag = Some(level.to_string());
            } else if a == "--contracts" {
                match raw.get(i + 1) {
                    Some(level) => {
                        contracts_flag = Some(level.clone());
                        i += 1;
                    }
                    None => {
                        return usage_error(
                            "`--contracts` needs a level: off, pre, ensure, invariant, or all",
                        )
                    }
                }
            } else {
                filtered.push(a.clone());
            }
            i += 1;
        }
    }
    let contracts_value = contracts_flag.or_else(|| std::env::var("YEV_CONTRACTS").ok());
    if let Some(value) = contracts_value {
        match parser::parse_contract_level(&value) {
            Some(level) => parser::set_contract_level(level),
            None => {
                return usage_error(&format!(
                    "unknown contract level `{value}`: use off, pre, ensure, invariant, or all"
                ))
            }
        }
    }
    if prove_contracts && cmd != "check" {
        return usage_error("`--prove-contracts` is only valid with `check`");
    }
    let rest: &[String] = &filtered;
    let help_scope: &[String] = if cmd == "run" {
        let end = rest.iter().position(|a| a == "--").unwrap_or(rest.len());
        &rest[..end]
    } else {
        rest
    };
    if help_scope.iter().any(|a| a == "--help" || a == "-h") {
        print!("{}", usage_text());
        return ExitCode::SUCCESS;
    }
    match cmd {
        "keygen" => {
            if rest.len() != 1 || rest[0].starts_with('-') {
                return usage_error("`keygen` takes exactly one key file path");
            }
            return cmd_keygen(&rest[0]);
        }
        "verify" => {
            if rest.len() != 1 || rest[0].starts_with('-') {
                return usage_error("`verify` takes exactly one package directory");
            }
            return cmd_verify(&rest[0]);
        }
        "disasm" => return cmd_disasm(rest),
        "assemble" => return cmd_assemble(rest),
        "sbom" => return cmd_sbom(rest),
        "audit" => return cmd_audit(rest),
        "bench" => return cmd_bench(rest),
        "plugin-run" => return cmd_plugin_run(rest),
        "trace" => return cmd_trace(rest, false),
        "profile" => return cmd_trace(rest, true),
        "debug" => return cmd_debug(rest),
        "dap" => return cmd_dap(rest),
        "debug-native" => return native_debug::cmd_debug_native(rest),
        "publish" => return cmd_publish_args(rest),
        "yank" => return cmd_yank_args(rest, true),
        "unyank" => return cmd_yank_args(rest, false),
        "add" => return cmd_add_args(rest),
        "registry" => return cmd_registry(rest),
        "init" => return cmd_init(rest),
        "run" => return cmd_run(rest),
        "remove" => return cmd_remove(rest),
        "update" => return cmd_update(rest),
        "outdated" => return cmd_outdated(rest),
        "vendor" => return cmd_vendor(rest),
        "lock" => return cmd_lock(rest),
        "package" => return cmd_package(rest),
        "clean" => return cmd_clean(rest),
        "doctor" => return cmd_doctor(rest),
        "inspect" => return cmd_inspect(rest),
        "generate" => return cmd_generate(rest),
        "sign" => return cmd_sign(rest),
        "mobile" => return mobile_tools::cmd_mobile(rest, VERSION),
        _ => {}
    }
    // Reject flags where a plain positional argument is expected, and
    // wrong argument counts, per command.
    let no_flags = |rest: &[String]| -> Option<ExitCode> {
        rest.iter()
            .find(|a| a.starts_with('-'))
            .map(|a| usage_error(&format!("unknown flag `{a}` for `{cmd}`")))
    };
    match cmd {
        "new" => {
            if rest.len() != 1 {
                return usage_error("`new` takes exactly one argument");
            }
            if let Some(code) = no_flags(rest) {
                return code;
            }
        }
        // Closure24: check/lint/doc accept
        // `--allow-build-scripts` so checking an entry
        // whose `[build] include` output does not
        // exist yet can run the script first (with
        // the same explicit approval build/test
        // require) instead of only reporting the
        // missing generated file.
        "lint" | "doc" | "check" => {
            let positional: Vec<&String> = rest
                .iter()
                .filter(|a| a.as_str() != "--allow-build-scripts")
                .collect();
            if positional.len() != 1
                || rest
                    .iter()
                    .any(|a| a.starts_with('-') && a.as_str() != "--allow-build-scripts")
            {
                return usage_error(&format!(
                    "`{cmd}` takes one file argument and optional --allow-build-scripts"
                ));
            }
            if rest.iter().any(|a| a == "--allow-build-scripts") {
                std::env::set_var("YEV_ALLOW_BUILD_SCRIPTS", "1");
            }
        }
        "emit-yir" | "emit-asm" | "emit-asm-aarch64" => {
            let positional: Vec<&String> = rest.iter().filter(|a| a.as_str() != "--opt").collect();
            if positional.len() != 1
                || rest
                    .iter()
                    .any(|a| a.starts_with('-') && a.as_str() != "--opt")
            {
                return usage_error(&format!(
                    "`{cmd}` takes one file argument and optional --opt"
                ));
            }
        }
        "fmt" => return cmd_fmt(rest),
        "test" => return cmd_test(rest),
        "build" => return cmd_build(rest),
        _ => return usage_error(&format!("unknown command `{cmd}`")),
    }
    match cmd {
        "new" => cmd_new(&rest[0]),
        "lint" => cmd_lint(rest.iter().find(|a| !a.starts_with('-')).unwrap()),
        "doc" => cmd_doc(rest.iter().find(|a| !a.starts_with('-')).unwrap()),
        _ => {
            // check / emit-*
            let emit_opt = rest.iter().any(|a| a == "--opt");
            let path = rest
                .iter()
                .find(|a| a.as_str() != "--opt" && a.as_str() != "--allow-build-scripts")
                .unwrap_or(&rest[0]);
            // Closure24: run approved build scripts /
            // report missing generated includes before
            // the frontend sees the entry (check and
            // emit-* alike).
            if let Err(code) = prepare_entry_generated(path, cmd) {
                return code;
            }
            let src = match read_source(path) {
                Ok(s) => s,
                Err(code) => return code,
            };
            let mut front = match frontend(path, &src) {
                Ok(f) => f,
                Err(errors) => {
                    print_errors(&errors);
                    return ExitCode::from(1);
                }
            };
            if cmd == "check" {
                if prove_contracts {
                    return cmd_prove_contracts(path, &src, &front.files);
                }
                println!("ok: {path}");
                return ExitCode::SUCCESS;
            }
            let mut module = yir::lower(&front.prog, &mut front.checker);
            opt::eliminate_tail_calls(&mut module);
            if emit_opt {
                opt::optimize(&mut module);
            }
            if let Err(e) = module.verify() {
                eprintln!("yevc: internal error: invalid YIR: {e}");
                return ExitCode::from(2);
            }
            match cmd {
                "emit-yir" => print!("{}", module.to_text()),
                "emit-asm" => {
                    print!("{}", codegen::emit_asm(&module, codegen::Runtime::Syscall))
                }
                _ => print!("{}", codegen_aarch64::emit_asm_aarch64(&module)),
            }
            ExitCode::SUCCESS
        }
    }
}

/// `yevc check --prove-contracts <file.yev>`: after the
/// normal frontend succeeds, prove the `ensures` clauses
/// of the root file and every file it imports
/// (transitively; closure batch 19) in the linear integer
/// model (src/contract_prove.rs). Imported owners are
/// reported as `<file>::<owner>`. Exit 1 when a clause is
/// refuted; unproven clauses are reported by name and
/// keep their runtime checks.
fn cmd_prove_contracts(path: &str, src: &str, files: &[String]) -> ExitCode {
    // (display path, source) for the root and each import,
    // deduplicated by canonical path.
    let mut sources: Vec<(String, String, bool)> = vec![(path.to_string(), src.to_string(), true)];
    let mut seen: std::collections::HashSet<std::path::PathBuf> = std::collections::HashSet::new();
    if let Ok(canon) = std::path::Path::new(path).canonicalize() {
        seen.insert(canon);
    }
    for file in files.iter().skip(1) {
        let canon = match std::path::Path::new(file).canonicalize() {
            Ok(c) => c,
            Err(_) => continue,
        };
        if !seen.insert(canon.clone()) {
            continue;
        }
        match std::fs::read_to_string(&canon) {
            Ok(text) => sources.push((file.clone(), text, false)),
            Err(_) => continue,
        }
    }
    let mut verdicts = Vec::new();
    for (file, text, is_root) in &sources {
        let toks = match lexer::lex(text) {
            Ok(t) => t,
            Err(errors) => {
                for d in &errors {
                    eprintln!("{}", d.render(file));
                }
                return ExitCode::from(1);
            }
        };
        let mut file_parser = parser::Parser::new(toks).for_formatting();
        file_parser.set_source_name(file);
        let prog = match file_parser.parse_program() {
            Ok(p) => p,
            Err(d) => {
                eprintln!("{}", d.render(file));
                return ExitCode::from(1);
            }
        };
        for mut verdict in contract_prove::prove_program(&prog) {
            if !is_root {
                verdict.owner = format!("{file}::{}", verdict.owner);
            }
            verdicts.push(verdict);
        }
    }
    let mut proven = 0;
    let mut refuted = 0;
    let mut unproven = 0;
    for v in &verdicts {
        match &v.verdict {
            contract_prove::Verdict::Proven => {
                proven += 1;
                println!("prove: {} {}[{}] proven", v.owner, v.kind, v.clause);
            }
            contract_prove::Verdict::Refuted => {
                refuted += 1;
                println!("prove: {} {}[{}] refuted", v.owner, v.kind, v.clause);
            }
            contract_prove::Verdict::Unproven(why) => {
                unproven += 1;
                println!(
                    "prove: {} {}[{}] unproven ({why})",
                    v.owner, v.kind, v.clause
                );
            }
        }
    }
    println!("contracts: {proven} proven, {refuted} refuted, {unproven} unproven");
    if refuted > 0 {
        return ExitCode::from(1);
    }
    println!("ok: {path}");
    ExitCode::SUCCESS
}

/// Closure batch 33 helpers for `plugin-run`: the
/// runner's manifest validation mirrors
/// `std/plugin.yev` exactly (before batch 33 it was a
/// lax prefix scan: duplicate `@plugin`/`@entry`
/// last-won, bad names/versions, unknown directives,
/// `@depends`/`@abi`/`@hook` silently ignored).
fn plugin_manifest_name_valid(name: &str) -> bool {
    !name.is_empty()
        && name.len() <= 64
        && name.as_bytes()[0].is_ascii_lowercase()
        && name
            .bytes()
            .all(|b| b.is_ascii_lowercase() || b.is_ascii_digit() || b == b'-' || b == b'_')
}

fn plugin_manifest_entry_valid(entry: &str) -> bool {
    !entry.is_empty()
        && entry.len() <= 64
        && (entry.as_bytes()[0].is_ascii_alphabetic() || entry.as_bytes()[0] == b'_')
        && entry
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || b == b'_')
}

/// Strict Semantic Versioning 2.0.0, mirroring
/// `plugin_semver_parse` in std/plugin.yev.
fn plugin_manifest_version_valid(version: &str) -> bool {
    let ident_ok =
        |s: &str| !s.is_empty() && s.bytes().all(|b| b.is_ascii_alphanumeric() || b == b'-');
    let mut rest = version;
    if let Some(plus) = rest.find('+') {
        if !rest[plus + 1..].split('.').all(ident_ok) {
            return false;
        }
        rest = &rest[..plus];
    }
    if let Some(dash) = rest.find('-') {
        let pre = &rest[dash + 1..];
        for id in pre.split('.') {
            if !ident_ok(id) {
                return false;
            }
            if id.bytes().all(|b| b.is_ascii_digit()) && id.len() > 1 && id.starts_with('0') {
                return false;
            }
        }
        rest = &rest[..dash];
    }
    let parts: Vec<&str> = rest.split('.').collect();
    parts.len() == 3
        && parts.iter().all(|part| {
            !part.is_empty()
                && part.len() <= 9
                && part.bytes().all(|b| b.is_ascii_digit())
                && (part.len() == 1 || !part.starts_with('0'))
        })
}

/// Declared on a code line (`fn name(` / `pub fn name(`),
/// comments stripped, mirroring `plugin_entry_declared`.
fn plugin_fn_declared(source: &str, entry: &str) -> bool {
    for line in source.lines() {
        let code = line.split("//").next().unwrap_or("");
        let mut rest = code.trim();
        if let Some(stripped) = rest.strip_prefix("pub ") {
            rest = stripped.trim_start();
        }
        if let Some(after) = rest.strip_prefix("fn ") {
            let after = after.trim_start();
            if let Some(tail) = after.strip_prefix(entry) {
                if tail.trim_start().starts_with('(') {
                    return true;
                }
            }
        }
    }
    false
}

struct PluginManifestRs {
    name: String,
    version: String,
    capabilities: Vec<String>,
    permissions: Vec<String>,
    depends: Vec<String>,
    abi: u64,
    init_hook: String,
    shutdown_hook: String,
    entry: String,
    entries: Vec<(String, String)>,
}

fn plugin_parse_manifest_rs(source: &str) -> Result<PluginManifestRs, String> {
    let mut manifest = PluginManifestRs {
        name: String::new(),
        version: String::new(),
        capabilities: Vec::new(),
        permissions: Vec::new(),
        depends: Vec::new(),
        abi: 0,
        init_hook: String::new(),
        shutdown_hook: String::new(),
        entry: String::new(),
        entries: Vec::new(),
    };
    let mut seen_plugin = false;
    let mut seen_name = false;
    let mut seen_version = false;
    for line in source.lines() {
        let line = line.trim();
        let Some(rest) = line.strip_prefix("//") else {
            continue;
        };
        let rest = rest.trim();
        if !rest.starts_with('@') {
            continue;
        }
        let words: Vec<&str> = rest.split_whitespace().collect();
        match words[0] {
            "@plugin" => {
                if seen_plugin {
                    return Err("duplicate @plugin directive".into());
                }
                seen_plugin = true;
                for word in &words[1..] {
                    if let Some(v) = word.strip_prefix("name=") {
                        if seen_name {
                            return Err("duplicate name= field".into());
                        }
                        seen_name = true;
                        manifest.name = v.to_string();
                    } else if let Some(v) = word.strip_prefix("version=") {
                        if seen_version {
                            return Err("duplicate version= field".into());
                        }
                        seen_version = true;
                        manifest.version = v.to_string();
                    } else {
                        return Err("unknown @plugin field".into());
                    }
                }
            }
            "@capability" => {
                if words.len() != 2 || !plugin_manifest_name_valid(words[1]) {
                    return Err("malformed @capability".into());
                }
                if manifest.capabilities.iter().any(|c| c == words[1]) {
                    return Err("duplicate capability".into());
                }
                manifest.capabilities.push(words[1].to_string());
            }
            "@permission" => {
                if words.len() != 2 {
                    return Err("malformed @permission".into());
                }
                if manifest.permissions.iter().any(|p| p == words[1]) {
                    return Err("duplicate permission".into());
                }
                manifest.permissions.push(words[1].to_string());
            }
            "@depends" => {
                if words.len() < 2 {
                    return Err("malformed @depends (want capability@range)".into());
                }
                let req = words[1..].join(" ");
                let Some(at) = req.find('@') else {
                    return Err("malformed @depends (want capability@range)".into());
                };
                if !plugin_manifest_name_valid(&req[..at]) || req[at + 1..].is_empty() {
                    return Err("malformed @depends (want capability@range)".into());
                }
                if manifest
                    .depends
                    .iter()
                    .any(|d| d.split('@').next() == Some(&req[..at]))
                {
                    return Err("duplicate @depends capability".into());
                }
                manifest.depends.push(req);
            }
            "@abi" => {
                if words.len() != 2 || manifest.abi != 0 {
                    return Err("malformed or duplicate @abi".into());
                }
                match words[1].parse::<u64>() {
                    Ok(v) if v >= 1 => manifest.abi = v,
                    _ => return Err("@abi takes a positive integer".into()),
                }
            }
            "@hook" => {
                if words.len() != 3 {
                    return Err("malformed @hook (want @hook init|shutdown <fn>)".into());
                }
                match words[1] {
                    "init" if manifest.init_hook.is_empty() => {
                        manifest.init_hook = words[2].to_string()
                    }
                    "shutdown" if manifest.shutdown_hook.is_empty() => {
                        manifest.shutdown_hook = words[2].to_string()
                    }
                    _ => return Err("malformed or duplicate @hook".into()),
                }
            }
            "@entry" => {
                if words.len() != 2 || !manifest.entry.is_empty() {
                    return Err("malformed or duplicate @entry".into());
                }
                manifest.entry = words[1].to_string();
            }
            "@entry-for" => {
                if words.len() != 3 || !plugin_manifest_name_valid(words[1]) {
                    return Err("malformed @entry-for (want @entry-for \
                         <capability> <fn>)"
                        .into());
                }
                if manifest.entries.iter().any(|(cap, _)| cap == words[1]) {
                    return Err("duplicate @entry-for capability".into());
                }
                manifest
                    .entries
                    .push((words[1].to_string(), words[2].to_string()));
            }
            other => return Err(format!("unknown directive: {other}")),
        }
    }
    if !seen_plugin {
        return Err("missing @plugin directive".into());
    }
    if !plugin_manifest_name_valid(&manifest.name) {
        return Err("invalid plugin name".into());
    }
    if !plugin_manifest_version_valid(&manifest.version) {
        return Err("invalid plugin version (want MAJOR.MINOR.PATCH)".into());
    }
    if manifest.capabilities.is_empty() {
        return Err("plugin declares no capability".into());
    }
    if manifest.entry.is_empty() && manifest.entries.is_empty() {
        return Err("missing @entry directive".into());
    }
    if !manifest.entry.is_empty() && !plugin_manifest_entry_valid(&manifest.entry) {
        return Err("invalid @entry name".into());
    }
    for (cap, func) in &manifest.entries {
        if !manifest.capabilities.contains(cap) {
            return Err(format!("@entry-for undeclared capability: {cap}"));
        }
        if !plugin_manifest_entry_valid(func) {
            return Err(format!("invalid @entry-for function name: {func}"));
        }
    }
    if manifest.entry.is_empty() {
        for cap in &manifest.capabilities {
            if !manifest.entries.iter().any(|(c, _)| c == cap) {
                return Err(format!(
                    "capability has no entry (no @entry and no \
                     @entry-for): {cap}"
                ));
            }
        }
    }
    for hook in [&manifest.init_hook, &manifest.shutdown_hook] {
        if !hook.is_empty() && !plugin_manifest_entry_valid(hook) {
            return Err(format!("invalid @hook function name: {hook}"));
        }
    }
    Ok(manifest)
}

/// Plain relative imports of one source file:
/// `import "path";` lines only. Any other import form
/// (alias, names, `pkg:`, `generated:`) is an error
/// naming the line, so nothing is silently unaudited.
fn plugin_plain_imports(source: &str) -> Result<Vec<String>, String> {
    let mut imports = Vec::new();
    for line in source.lines() {
        let trimmed = line.trim_start();
        let Some(rest) = trimmed.strip_prefix("import") else {
            continue;
        };
        if !rest.starts_with(|c: char| c.is_whitespace() || c == '"') {
            continue;
        }
        let rest = rest.trim_start();
        let Some(rest) = rest.strip_prefix('"') else {
            return Err(format!(
                "sandbox: only plain relative imports are allowed \
                 in isolated plugins: {}",
                trimmed.trim()
            ));
        };
        let Some(end) = rest.find('"') else {
            return Err(format!(
                "sandbox: malformed import in isolated plugin: {}",
                trimmed.trim()
            ));
        };
        let path = &rest[..end];
        let tail = rest[end + 1..].trim();
        if !(tail.is_empty() || tail == ";" || tail.starts_with("//")) {
            return Err(format!(
                "sandbox: only plain relative imports are allowed \
                 in isolated plugins: {}",
                trimmed.trim()
            ));
        }
        imports.push(path.to_string());
    }
    Ok(imports)
}

/// Lexical audit of one plugin file against the
/// permissions the plugin *declared* (closure batch 33:
/// before this the audit gated on the host-granted set,
/// so a plugin could use a capability it never declared
/// whenever the host granted it). Annotations and macro
/// invocations are refused like the std audit, and
/// `async`/`await` are caught as keyword tokens (the
/// identifier scan never saw them).
fn plugin_audit_source(source: &str, declared: &[String], label: &str) -> Result<(), String> {
    if let Ok(toks) = lexer::lex(source) {
        for (i, token) in toks.iter().enumerate() {
            match &token.tok {
                lexer::Tok::Async | lexer::Tok::Await => {
                    return Err(format!(
                        "sandbox: async/await is refused in isolated \
                         plugin source ({label})"
                    ));
                }
                lexer::Tok::At => {
                    let annotation_at = i == 0
                        || matches!(
                            toks[i - 1].tok,
                            lexer::Tok::Semi | lexer::Tok::LBrace | lexer::Tok::RBrace
                        );
                    if annotation_at {
                        return Err(format!(
                            "sandbox: annotations are refused in \
                             isolated plugin source ({label})"
                        ));
                    }
                }
                lexer::Tok::Ident(name)
                    if matches!(toks.get(i + 1).map(|t| &t.tok), Some(lexer::Tok::Bang))
                        && matches!(toks.get(i + 2).map(|t| &t.tok), Some(lexer::Tok::LParen)) =>
                {
                    return Err(format!(
                        "sandbox: macro invocation `{name}!` is \
                             refused in isolated plugin source ({label})"
                    ));
                }
                _ => {}
            }
        }
    }
    for ident in source_identifiers(source) {
        if ident == "main" {
            return Err(format!(
                "sandbox: plugin must not define `main` (the isolated \
                 runner owns it) ({label})"
            ));
        }
        if matches!(
            ident.as_str(),
            "spawn"
                | "spawn_cancellable"
                | "exit"
                | "panic"
                | "assert"
                | "assert_eq"
                | "assert_ne"
                | "actor"
                | "macro"
        ) {
            return Err(format!(
                "sandbox: `{ident}` is refused in isolated plugin \
                 source ({label})"
            ));
        }
        let needed = build_script_permission_for(&ident);
        if needed == "!" {
            return Err(format!(
                "sandbox: `{ident}` is refused in isolated plugin \
                 source ({label})"
            ));
        }
        if !needed.is_empty() && !declared.iter().any(|g| g == needed) {
            return Err(format!(
                "sandbox: `{ident}` needs permission `{needed}` \
                 which the plugin did not declare ({label})"
            ));
        }
    }
    Ok(())
}

/// `yevc plugin-run <plugin.yev> --capability <cap>
/// [--input <s>] [--permissions a,b] [--timeout-ms n]
/// [--host-abi n] [--work-dir <dir>]` (closure batch
/// 27, stage 7 plugin runtime isolation; batch 33
/// closure): execute plugin source isolated from the
/// host. The manifest is validated exactly as
/// `std/plugin.yev` validates it (name, strict semver,
/// capabilities, permissions, `@depends`, `@abi`,
/// `@hook`, `@entry` / per-capability `@entry-for`, no
/// duplicates or unknown directives); the capability
/// must be declared and every declared permission
/// host-granted via `--permissions`. The lexical audit
/// gates builtin families on the *declared* permissions
/// (least privilege: a host grant the plugin never
/// declared unlocks nothing), over the plugin file and
/// every file it imports: plain relative imports are
/// allowed when they resolve inside the plugin's own
/// directory (symlink escapes refused), are audited
/// the same way, and are staged preserving their
/// relative paths. `@hook init`/`shutdown` functions
/// run inside the child around the entry; a declared
/// `@abi` needs `--host-abi` at least as large;
/// `@depends` is refused by name (one plugin cannot
/// satisfy another plugin's dependency — the registry
/// in std/plugin.yev is that surface). The entry
/// `fn <entry>(argument: String) -> String` is compiled
/// into its own binary and run as a child process in
/// the same OS sandbox as build scripts (Linux
/// Landlock/seccomp/namespaces where probed and
/// reported, cleared environment, network only with a
/// declared+granted `network` permission, reads of the
/// plugin directory only with `storage-read`, the
/// output directory writable only with declared
/// `storage-write`), with a wall-clock timeout that
/// kills the whole process group and a 1 MiB cap on
/// stdout and stderr enforced while the child runs.
/// Plugin stdout is the command stdout; a crash,
/// timeout or refusal is a named error and exit 1,
/// never a host crash. On platforms without probed
/// sandbox layers the run is process isolation + audit
/// + cleared env + timeout, reported as exactly that on stderr.
fn cmd_plugin_run(args: &[String]) -> ExitCode {
    let mut path: Option<String> = None;
    let mut capability: Option<String> = None;
    let mut input = String::new();
    let mut granted: Vec<String> = Vec::new();
    let mut timeout_ms: u64 = 10_000;
    let mut host_abi: Option<u64> = None;
    let mut work_dir: Option<std::path::PathBuf> = None;
    let mut i = 0;
    while i < args.len() {
        let arg = &args[i];
        let take = |i: &mut usize, flag: &str| -> Option<String> {
            if let Some(v) = arg.strip_prefix(&format!("{flag}=")) {
                return Some(v.to_string());
            }
            if arg == flag {
                *i += 1;
                return args.get(*i).cloned();
            }
            None
        };
        if arg.starts_with("--capability") {
            match take(&mut i, "--capability") {
                Some(v) => capability = Some(v),
                None => return usage_error("`plugin-run --capability` needs a capability name"),
            }
        } else if arg.starts_with("--input") {
            match take(&mut i, "--input") {
                Some(v) => input = v,
                None => return usage_error("`plugin-run --input` needs a value"),
            }
        } else if arg.starts_with("--permissions") {
            match take(&mut i, "--permissions") {
                Some(v) => {
                    granted = v
                        .split(',')
                        .map(|p| p.trim().to_string())
                        .filter(|p| !p.is_empty())
                        .collect()
                }
                None => return usage_error("`plugin-run --permissions` needs a comma list"),
            }
        } else if arg.starts_with("--timeout-ms") {
            match take(&mut i, "--timeout-ms").and_then(|v| v.parse::<u64>().ok()) {
                Some(v) if v > 0 && v <= 600_000 => timeout_ms = v,
                _ => return usage_error("`plugin-run --timeout-ms` needs 1..600000"),
            }
        } else if arg.starts_with("--host-abi") {
            match take(&mut i, "--host-abi").and_then(|v| v.parse::<u64>().ok()) {
                Some(v) if v >= 1 => host_abi = Some(v),
                _ => return usage_error("`plugin-run --host-abi` needs a positive integer"),
            }
        } else if arg.starts_with("--work-dir") {
            match take(&mut i, "--work-dir") {
                Some(v) => work_dir = Some(std::path::PathBuf::from(v)),
                None => return usage_error("`plugin-run --work-dir` needs a directory"),
            }
        } else if arg.starts_with('-') {
            return usage_error(&format!("unknown flag `{arg}` for `plugin-run`"));
        } else if path.is_none() {
            path = Some(arg.clone());
        } else {
            return usage_error("`plugin-run` takes exactly one plugin file");
        }
        i += 1;
    }
    let (Some(path), Some(capability)) = (path, capability) else {
        return usage_error(
            "`plugin-run` takes <plugin.yev> --capability <cap> [--input <s>] \
             [--permissions a,b] [--timeout-ms <ms>] [--host-abi <n>] \
             [--work-dir <dir>]",
        );
    };
    let known = [
        "log",
        "storage-read",
        "storage-write",
        "network",
        "env",
        "clock",
        "device",
    ];
    for permission in &granted {
        if !known.contains(&permission.as_str()) {
            eprintln!("yevc: plugin-run: unknown permission `{permission}`");
            return ExitCode::from(2);
        }
    }
    let src = match read_source(&path) {
        Ok(s) => s,
        Err(code) => return code,
    };
    let refuse = |msg: String| -> ExitCode {
        eprintln!("yevc: plugin-run: {msg}");
        ExitCode::from(1)
    };
    let manifest = match plugin_parse_manifest_rs(&src) {
        Ok(m) => m,
        Err(e) => return refuse(format!("invalid plugin manifest: {e}")),
    };
    let name = manifest.name.clone();
    if !manifest.capabilities.contains(&capability) {
        return refuse(format!(
            "plugin `{name}` does not declare capability `{capability}` (declared: {})",
            manifest.capabilities.join(", ")
        ));
    }
    for permission in &manifest.permissions {
        if !known.contains(&permission.as_str()) {
            return refuse(format!(
                "plugin `{name}` declares unknown permission `{permission}`"
            ));
        }
        if !granted.contains(permission) {
            return refuse(format!(
                "plugin `{name}` declares permission `{permission}` which the host \
                 did not grant (pass --permissions {permission} to grant it)"
            ));
        }
    }
    if let Some(req) = manifest.depends.first() {
        return refuse(format!(
            "plugin `{name}` depends on `{req}`, which a single-plugin \
             isolated run cannot satisfy; load it through the \
             std/plugin.yev registry with its dependencies"
        ));
    }
    if manifest.abi > 0 {
        match host_abi {
            None => {
                return refuse(format!(
                    "plugin `{name}` declares @abi {}; pass --host-abi \
                     <n> with the host ABI version to run it",
                    manifest.abi
                ))
            }
            Some(host) if manifest.abi > host => {
                return refuse(format!(
                    "plugin `{name}` declares @abi {} newer than host \
                     ABI {host}",
                    manifest.abi
                ))
            }
            _ => {}
        }
    }
    let entry = manifest
        .entries
        .iter()
        .find(|(cap, _)| cap == &capability)
        .map(|(_, func)| func.clone())
        .unwrap_or_else(|| manifest.entry.clone());
    // Resolve the import graph confined to the plugin
    // directory; audit every file; stage preserving
    // relative paths.
    let plugin_abs = match std::path::Path::new(&path).canonicalize() {
        Ok(p) => p,
        Err(e) => {
            eprintln!("yevc: plugin-run: cannot resolve {path}: {e}");
            return ExitCode::from(2);
        }
    };
    let root = plugin_abs
        .parent()
        .map(|p| p.to_path_buf())
        .unwrap_or_else(|| std::path::PathBuf::from("."));
    let mut staged: Vec<(std::path::PathBuf, String)> = Vec::new();
    let mut queue: Vec<std::path::PathBuf> = vec![plugin_abs.clone()];
    let mut visited: Vec<std::path::PathBuf> = Vec::new();
    while let Some(file) = queue.pop() {
        if visited.contains(&file) {
            continue;
        }
        visited.push(file.clone());
        let Ok(rel) = file.strip_prefix(&root) else {
            return refuse(format!(
                "sandbox: import escapes the plugin directory: {}",
                file.display()
            ));
        };
        let rel = rel.to_path_buf();
        let source = if file == plugin_abs {
            src.clone()
        } else {
            match std::fs::read_to_string(&file) {
                Ok(s) => s,
                Err(e) => {
                    return refuse(format!(
                        "cannot read imported plugin file {}: {e}",
                        rel.display()
                    ))
                }
            }
        };
        if file != plugin_abs {
            for line in source.lines() {
                let line = line.trim();
                if line.starts_with("//") && line[2..].trim_start().starts_with('@') {
                    return refuse(format!(
                        "sandbox: manifest directives belong in the \
                         plugin file, not in imported {}",
                        rel.display()
                    ));
                }
            }
        }
        if let Err(e) =
            plugin_audit_source(&source, &manifest.permissions, &rel.display().to_string())
        {
            return refuse(e);
        }
        let imports = match plugin_plain_imports(&source) {
            Ok(imports) => imports,
            Err(e) => return refuse(e),
        };
        for import in imports {
            let import_path = std::path::Path::new(&import);
            if import_path.is_absolute() || import.contains(':') || !import.ends_with(".yev") {
                return refuse(format!(
                    "sandbox: import refused (isolated plugins may \
                     only import relative .yev files inside the \
                     plugin directory): {import}"
                ));
            }
            let base = file.parent().unwrap_or(&root);
            let resolved = match base.join(import_path).canonicalize() {
                Ok(p) => p,
                Err(_) => {
                    return refuse(format!(
                        "sandbox: imported file not found: {import} \
                         (from {})",
                        rel.display()
                    ))
                }
            };
            if !resolved.starts_with(&root) {
                return refuse(format!(
                    "sandbox: import escapes the plugin directory: \
                     {import} (from {})",
                    rel.display()
                ));
            }
            queue.push(resolved);
        }
        staged.push((rel, source));
    }
    for func in [&entry, &manifest.init_hook, &manifest.shutdown_hook] {
        if !func.is_empty()
            && !staged
                .iter()
                .any(|(_, source)| plugin_fn_declared(source, func))
        {
            return refuse(format!(
                "plugin `{name}` function `{func}` is not declared \
                 in the plugin source"
            ));
        }
    }
    // Compile the staged plugin plus a host-owned wrapper.
    let work = match work_dir {
        Some(dir) => dir,
        None => match fresh_temp_dir("plugin-run") {
            Some(dir) => dir,
            None => {
                eprintln!("yevc: plugin-run: cannot create a fresh temp work dir");
                return ExitCode::from(2);
            }
        },
    };
    let out_dir = work.join("out");
    let src_dir = work.join("src");
    if let Err(e) =
        std::fs::create_dir_all(&out_dir).and_then(|()| std::fs::create_dir_all(&src_dir))
    {
        eprintln!("yevc: plugin-run: cannot create {}: {e}", work.display());
        return ExitCode::from(2);
    }
    let plugin_rel = plugin_abs
        .strip_prefix(&root)
        .unwrap_or(&plugin_abs)
        .to_path_buf();
    for (rel, source) in &staged {
        let dest = src_dir.join(rel);
        if let Some(parent) = dest.parent() {
            if let Err(e) = std::fs::create_dir_all(parent) {
                eprintln!("yevc: plugin-run: cannot create {}: {e}", parent.display());
                return ExitCode::from(2);
            }
        }
        if let Err(e) = std::fs::write(&dest, source) {
            eprintln!("yevc: plugin-run: cannot write {}: {e}", dest.display());
            return ExitCode::from(2);
        }
    }
    let mut wrapper_name = "__yev_plugin_wrapper.yev".to_string();
    while staged
        .iter()
        .any(|(rel, _)| rel == &std::path::PathBuf::from(&wrapper_name))
    {
        wrapper_name = format!("_{wrapper_name}");
    }
    let wrapper_path = src_dir.join(&wrapper_name);
    let mut wrapper = format!(
        "import \"{}\";\nfn main() -> Int {{\n",
        plugin_rel.display().to_string().replace('\\', "/")
    );
    if !manifest.init_hook.is_empty() {
        wrapper.push_str(&format!(
            "    let __yev_init = {}(\"init\");\n",
            manifest.init_hook
        ));
    }
    wrapper.push_str(&format!("    println({entry}(arg(2)));\n"));
    if !manifest.shutdown_hook.is_empty() {
        wrapper.push_str(&format!(
            "    let __yev_shutdown = {}(\"shutdown\");\n",
            manifest.shutdown_hook
        ));
    }
    wrapper.push_str("    return 0;\n}\n");
    if let Err(e) = std::fs::write(&wrapper_path, &wrapper) {
        eprintln!("yevc: plugin-run: cannot write wrapper: {e}");
        return ExitCode::from(2);
    }
    let wrapper_display = wrapper_path.to_string_lossy().to_string();
    let mut front = match frontend(&wrapper_display, &wrapper) {
        Ok(f) => f,
        Err(errors) => {
            print_errors(&errors);
            return refuse(format!("plugin `{name}` does not compile"));
        }
    };
    let module = yir::lower(&front.prog, &mut front.checker);
    if let Err(e) = module.verify() {
        eprintln!("yevc: internal error: invalid YIR: {e}");
        return ExitCode::from(2);
    }
    let bin = work.join("plugin-bin");
    let code = build(&module, &bin.to_string_lossy(), false, true);
    if code != ExitCode::SUCCESS {
        return code;
    }
    // Run isolated. Effective permissions are the
    // declared ones (already checked host-granted).
    let out_abs = out_dir.canonicalize().unwrap_or_else(|_| out_dir.clone());
    let bin_abs = bin.canonicalize().unwrap_or_else(|_| bin.clone());
    let caps = build_sandbox_caps();
    let declared = &manifest.permissions;
    let network_granted = declared.iter().any(|g| g == "network");
    let out_writable = declared.iter().any(|g| g == "storage-write");
    let read_dirs: Vec<std::path::PathBuf> = if declared.iter().any(|g| g == "storage-read") {
        vec![root.clone()]
    } else {
        Vec::new()
    };
    let sandbox = match build_sandbox_linux::prepare(
        caps,
        network_granted,
        &out_abs,
        &bin_abs,
        &read_dirs,
        timeout_ms,
        out_writable,
    ) {
        Ok(s) => s,
        Err(e) => {
            eprintln!("yevc: plugin-run: cannot prepare the sandbox: {e}");
            return ExitCode::from(2);
        }
    };
    let stdout_path = work.join("plugin.out");
    let stderr_path = work.join("plugin.err");
    let (Ok(stdout_file), Ok(stderr_file)) = (
        std::fs::File::create(&stdout_path),
        std::fs::File::create(&stderr_path),
    ) else {
        eprintln!("yevc: plugin-run: cannot create output files");
        return ExitCode::from(2);
    };
    let mut command = std::process::Command::new(&bin_abs);
    command
        .arg(&capability)
        .arg(&input)
        .current_dir(&out_abs)
        .env_clear()
        .env("YEV_PLUGIN_NAME", &name)
        .env("YEV_PLUGIN_CAPABILITY", &capability)
        .env("YEV_PLUGIN_SANDBOX", caps.short())
        .stdin(std::process::Stdio::null())
        .stdout(stdout_file)
        .stderr(stderr_file);
    #[cfg(unix)]
    {
        use std::os::unix::process::CommandExt;
        // SAFETY: the closure only calls the sandbox
        // installer on data prepared before the fork.
        unsafe {
            command.pre_exec(move || sandbox.install());
        }
    }
    #[cfg(not(unix))]
    let _ = &sandbox;
    eprintln!(
        "plugin-run: {name} capability={capability} sandbox={} permissions={}",
        caps.short(),
        if declared.is_empty() {
            "none".to_string()
        } else {
            declared.join(",")
        }
    );
    let mut child = match command.spawn() {
        Ok(child) => child,
        Err(e) => {
            eprintln!("yevc: plugin-run: cannot run isolated plugin: {e}");
            return ExitCode::from(2);
        }
    };
    let deadline = std::time::Instant::now() + std::time::Duration::from_millis(timeout_ms);
    let mut output_exceeded = false;
    let status = loop {
        match child.try_wait() {
            Ok(Some(status)) => break Some(status),
            Ok(None) => {
                // Enforce the output cap while the child
                // runs, not after it has filled the disk.
                let over = [&stdout_path, &stderr_path].iter().any(|p| {
                    std::fs::metadata(p)
                        .map(|m| m.len() > 1024 * 1024)
                        .unwrap_or(false)
                });
                if over {
                    output_exceeded = true;
                    build_sandbox_linux::kill_process_group(child.id());
                    let _ = child.kill();
                    let _ = child.wait();
                    break None;
                }
                if std::time::Instant::now() >= deadline {
                    build_sandbox_linux::kill_process_group(child.id());
                    let _ = child.kill();
                    let _ = child.wait();
                    break None;
                }
                std::thread::sleep(std::time::Duration::from_millis(2));
            }
            Err(e) => {
                eprintln!("yevc: plugin-run: wait failed: {e}");
                return ExitCode::from(2);
            }
        }
    };
    build_sandbox_linux::kill_process_group(child.id());
    let stdout = std::fs::read(&stdout_path).unwrap_or_default();
    let stderr = std::fs::read_to_string(&stderr_path).unwrap_or_default();
    if output_exceeded {
        return refuse(format!(
            "plugin `{name}` output exceeds the 1 MiB cap and was killed"
        ));
    }
    match status {
        None => refuse(format!(
            "plugin `{name}` timed out after {timeout_ms}ms and was killed"
        )),
        Some(status) if status.success() => {
            if stdout.len() > 1024 * 1024 {
                return refuse(format!("plugin `{name}` output exceeds the 1 MiB cap"));
            }
            print!("{}", String::from_utf8_lossy(&stdout));
            if !stderr.is_empty() {
                eprint!("{stderr}");
            }
            ExitCode::SUCCESS
        }
        Some(status) => {
            let excerpt: String = stderr.lines().take(5).collect::<Vec<_>>().join("\n");
            refuse(format!(
                "plugin `{name}` failed in isolation ({status}){}",
                if excerpt.is_empty() {
                    String::new()
                } else {
                    format!(": {excerpt}")
                }
            ))
        }
    }
}

/// `yevc disasm <executable> [--check]`: disassemble a YEV-built
/// ELF into YEV assembler syntax. With `--check`, additionally
/// re-assemble + re-link the output and verify the section bytes
/// and entry point match the original exactly (round-trip proof).
fn cmd_disasm(args: &[String]) -> ExitCode {
    let mut check = false;
    let mut path: Option<&String> = None;
    for arg in args {
        match arg.as_str() {
            "--check" => check = true,
            other if other.starts_with('-') => {
                return usage_error(&format!("unknown flag `{other}` for `disasm`"));
            }
            _ => {
                if path.is_some() {
                    return usage_error("`disasm` takes exactly one executable");
                }
                path = Some(arg);
            }
        }
    }
    let Some(path) = path else {
        return usage_error("`disasm` takes an executable path");
    };
    let bytes = match std::fs::read(path) {
        Ok(b) => b,
        Err(e) => {
            eprintln!("yevc: cannot read {path}: {e}");
            return ExitCode::from(2);
        }
    };
    let result = if check {
        assembler::verify_disasm_roundtrip(&bytes)
    } else {
        assembler::disassemble_elf(&bytes)
    };
    match result {
        Ok(dis) => {
            print!("{}", dis.text);
            if check {
                eprintln!(
                    "disasm: round-trip ok ({} instructions, {} labels, {} fallback bytes)",
                    dis.instructions, dis.labels, dis.fallback_bytes
                );
            }
            ExitCode::SUCCESS
        }
        Err(e) => {
            eprintln!("yevc: disasm: {e}");
            if check {
                ExitCode::from(1)
            } else {
                ExitCode::from(2)
            }
        }
    }
}

/// `yevc assemble <file.s> -o <output> [--entry <label>]`:
/// assemble x86-64 assembly in YEV's own dialect (the output
/// of `yevc emit-asm` or of the self-host compiler) and link
/// a static ELF with YEV's own assembler + linker. This is
/// the same path `yevc build` uses by default; exposing it
/// removes the external `cc`/`as`+`ld` step that assembling
/// self-host compiler output previously required
/// (closure36-e). Entry defaults to `_start`.
fn cmd_assemble(args: &[String]) -> ExitCode {
    let mut path: Option<&String> = None;
    let mut output: Option<&String> = None;
    let mut entry: &str = "_start";
    let mut i = 0;
    while i < args.len() {
        match args[i].as_str() {
            "-o" => {
                let Some(value) = args.get(i + 1) else {
                    return usage_error("`assemble -o` takes an output path");
                };
                if output.is_some() {
                    return usage_error("`assemble` takes exactly one `-o` output");
                }
                output = Some(value);
                i += 2;
            }
            "--entry" => {
                let Some(value) = args.get(i + 1) else {
                    return usage_error("`assemble --entry` takes a label");
                };
                entry = value;
                i += 2;
            }
            other if other.starts_with('-') => {
                return usage_error(&format!("unknown flag `{other}` for `assemble`"));
            }
            _ => {
                if path.is_some() {
                    return usage_error("`assemble` takes exactly one assembly file");
                }
                path = Some(&args[i]);
                i += 1;
            }
        }
    }
    let (Some(path), Some(output)) = (path, output) else {
        return usage_error("`assemble` takes <file.s> -o <output> [--entry <label>]");
    };
    let src = match std::fs::read_to_string(path) {
        Ok(s) => s,
        Err(e) => {
            eprintln!("yevc: cannot read {path}: {e}");
            return ExitCode::from(2);
        }
    };
    let assembled = match assembler::assemble(&src) {
        Ok(a) => a,
        Err(e) => {
            eprintln!("yevc: assembler error: {e}");
            return ExitCode::from(2);
        }
    };
    let elf = match assembler::link_elf_opts(&assembled, entry, false, &[]) {
        Ok(e) => e,
        Err(e) => {
            eprintln!("yevc: linker error: {e}");
            return ExitCode::from(2);
        }
    };
    if let Err(e) = std::fs::write(output, elf) {
        eprintln!("yevc: cannot write {output}: {e}");
        return ExitCode::from(2);
    }
    #[cfg(unix)]
    {
        use std::os::unix::fs::PermissionsExt;
        let _ = std::fs::set_permissions(output, std::fs::Permissions::from_mode(0o755));
    }
    println!("built: {output}");
    ExitCode::SUCCESS
}

/// Parse one `--features <a,b>` / `--features=<a,b>`
/// occurrence at `args[i]` (closure21: shared by
/// build/test/run/add). Entries may be root features,
/// `dep/feature` or weak `dep?/feature` requests.
/// Returns the next index, or a usage error.
fn parse_features_flag(
    args: &[String],
    i: usize,
    cmd: &str,
    features: &mut Vec<String>,
) -> Result<usize, ExitCode> {
    let (value, next) = if args[i] == "--features" {
        match args.get(i + 1) {
            Some(value) => (value.clone(), i + 2),
            None => {
                return Err(usage_error(&format!(
                    "`{cmd} --features` takes a comma-separated feature list"
                )))
            }
        }
    } else if let Some(value) = args[i].strip_prefix("--features=") {
        (value.to_string(), i + 1)
    } else {
        return Err(usage_error(&format!(
            "unknown flag `{}` for `{cmd}`",
            args[i]
        )));
    };
    for feature in value.split(',') {
        let feature = feature.trim();
        if feature.is_empty() {
            return Err(usage_error(&format!(
                "`{cmd} --features` takes a comma-separated feature list"
            )));
        }
        features.push(feature.to_string());
    }
    Ok(next)
}

fn cmd_build(args: &[String]) -> ExitCode {
    let Some(first) = args.first() else {
        return usage_error("`build` takes a file or project directory");
    };
    if first.starts_with('-') {
        return usage_error(&format!("unknown flag `{first}` for `build`"));
    }
    if std::path::Path::new(first).is_dir() {
        let mut locked = false;
        let mut offline = false;
        let mut features: Vec<String> = Vec::new();
        let mut allow_default = true;
        let mut i = 1;
        while i < args.len() {
            let flag = args[i].as_str();
            match flag {
                "--locked" => locked = true,
                "--offline" => offline = true,
                "--frozen" => {
                    locked = true;
                    offline = true;
                }
                "--no-default-features" => allow_default = false,
                "--allow-build-scripts" => std::env::set_var("YEV_ALLOW_BUILD_SCRIPTS", "1"),
                "--features" => match parse_features_flag(args, i, "build", &mut features) {
                    Ok(next) => i = next - 1,
                    Err(code) => return code,
                },
                other if other.starts_with("--features=") => {
                    match parse_features_flag(args, i, "build", &mut features) {
                        Ok(next) => i = next - 1,
                        Err(code) => return code,
                    }
                }
                other => {
                    return usage_error(&format!(
                        "unknown flag `{other}` for `build <project-dir>` (supported: --locked, --offline, --frozen, --features <a,b>, --no-default-features, --allow-build-scripts)"
                    ));
                }
            }
            i += 1;
        }
        return cmd_build_project_features(first, false, locked, offline, &features, allow_default);
    }
    // build <file.yev> -o <output> [--opt] [--opt-stats] [--linker=cc] [--debug-map] [--contracts=<level>]
    let mut output: Option<String> = None;
    let mut opt = false;
    let mut opt_stats = false;
    let mut use_cc = false;
    let mut debug_map = false;
    // Build profiles (spec 16.4, std/compiler_runtime.yev):
    // debug / release / profile / sanitized / reproducible.
    let mut mode: Option<String> = None;
    let mut lto = false;
    let mut size_first = false;
    let mut debug_info = false;
    let mut strip = false;
    let mut pgo_path: Option<String> = None;
    let mut i = 1;
    while i < args.len() {
        match args[i].as_str() {
            "-o" => {
                if output.is_some() {
                    return usage_error("`-o` given more than once");
                }
                match args.get(i + 1) {
                    Some(v) if !v.starts_with('-') => {
                        output = Some(v.clone());
                        i += 2;
                    }
                    _ => return usage_error("`-o` needs an output path"),
                }
            }
            "--opt" => {
                opt = true;
                i += 1;
            }
            "--opt-stats" => {
                opt = true;
                opt_stats = true;
                i += 1;
            }
            "--linker=cc" => {
                use_cc = true;
                i += 1;
            }
            "--debug-map" => {
                debug_map = true;
                i += 1;
            }
            "--lto" => {
                lto = true;
                opt = true;
                i += 1;
            }
            "--size" => {
                size_first = true;
                opt = true;
                i += 1;
            }
            "--debug-info" => {
                debug_info = true;
                i += 1;
            }
            "--strip" => {
                strip = true;
                i += 1;
            }
            other if other.starts_with("--mode=") => {
                let m = other["--mode=".len()..].to_string();
                if !["debug", "release", "profile", "sanitized", "reproducible"]
                    .contains(&m.as_str())
                {
                    return usage_error(&format!(
                        "unknown build mode `{m}` (debug|release|profile|sanitized|reproducible)"
                    ));
                }
                mode = Some(m);
                i += 1;
            }
            other if other.starts_with("--pgo=") => {
                pgo_path = Some(other["--pgo=".len()..].to_string());
                opt = true;
                i += 1;
            }
            other if other.starts_with('-') => {
                return usage_error(&format!("unknown flag `{other}` for `build`"));
            }
            other => {
                return usage_error(&format!("unexpected argument `{other}` for `build`"));
            }
        }
    }
    let Some(output) = output else {
        return usage_error("`build <file.yev>` needs `-o <output>`");
    };
    let path = first.clone();
    let src = match read_source(&path) {
        Ok(s) => s,
        Err(code) => return code,
    };
    let mut front = match frontend(&path, &src) {
        Ok(f) => f,
        Err(errors) => {
            print_errors(&errors);
            return ExitCode::from(1);
        }
    };
    let mut module = yir::lower(&front.prog, &mut front.checker);
    opt::eliminate_tail_calls(&mut module);
    // Mode policy mirrors crt_profile in std/compiler_runtime.yev.
    let mut sanitized = false;
    match mode.as_deref() {
        Some("debug") => {
            opt = false;
            debug_info = true;
            debug_map = true;
        }
        Some("release") => {
            opt = true;
            lto = true;
            strip = true;
        }
        Some("profile") => {
            opt = true;
            debug_info = true;
        }
        Some("sanitized") => {
            opt = true;
            debug_info = true;
            sanitized = true;
            if pgo_path.is_some() {
                return usage_error("PGO data is not used in sanitized mode (profile policy)");
            }
        }
        Some("reproducible") => {
            opt = true;
            lto = true;
            strip = true;
            if pgo_path.is_some() {
                // Reproducible only with the profile data locked
                // alongside; the caller locks it by passing the
                // same file — its hash is printed below.
                eprintln!("yevc: reproducible build with locked PGO data");
            }
        }
        _ => {}
    }
    if opt {
        let mut opts = opt::OptOptions {
            lto,
            size_first,
            ..Default::default()
        };
        if let Some(pgo) = &pgo_path {
            match load_pgo(pgo) {
                Ok(calls) => opts.pgo_calls = calls,
                Err(e) => {
                    eprintln!("yevc: {e}");
                    return ExitCode::from(2);
                }
            }
        }
        let stats = opt::optimize_with(&mut module, &opts);
        if opt_stats {
            eprintln!("opt: {stats}");
        }
    }
    if sanitized {
        let n = opt::sanitize(&mut module);
        if opt_stats {
            eprintln!("sanitize: {n} pointer checks");
        }
    }
    if let Err(e) = module.verify() {
        eprintln!("yevc: internal error: invalid YIR: {e}");
        return ExitCode::from(2);
    }
    if debug_map {
        let map_path = format!("{output}.yevmap.json");
        let mut entries = Vec::new();
        for f in &module.fns {
            let (file, line) = front.file_for_line(f.line);
            entries.push(format!(
                "    {{\"function\": \"{}\", \"symbol\": \"{}\", \"file\": \"{}\", \"line\": {}}}",
                tools::json_escape(&f.name),
                tools::json_escape(&codegen::mangle(&f.name)),
                tools::json_escape(&file),
                line.max(1)
            ));
        }
        let json = format!(
            "{{\n  \"format\": \"yev-debug-map 0.1\",\n  \"functions\": [\n{}\n  ]\n}}\n",
            entries.join(",\n")
        );
        if let Err(e) = std::fs::write(&map_path, json) {
            eprintln!("yevc: cannot write debug map {map_path}: {e}");
            return ExitCode::from(2);
        }
    }
    let debug_fns: Vec<assembler::DebugFn> = if debug_info && !use_cc {
        module
            .fns
            .iter()
            .map(|f| {
                let (file, line) = front.file_for_line(f.line);
                // Relative paths only: no absolute path is ever
                // embedded (reproducible-build policy).
                let file = std::path::Path::new(&file)
                    .file_name()
                    .map(|n| n.to_string_lossy().to_string())
                    .unwrap_or(file);
                assembler::DebugFn {
                    symbol: codegen::mangle(&f.name),
                    name: f.name.clone(),
                    file,
                    line: line.max(1) as u32,
                }
            })
            .collect()
    } else {
        Vec::new()
    };
    let code = build_ex(&module, &output, use_cc, false, strip, &debug_fns);
    if code == ExitCode::SUCCESS && mode.as_deref() == Some("reproducible") {
        if let Ok(bytes) = std::fs::read(&output) {
            println!("sha256: {}", tools::sha256_hex(&bytes));
        }
    }
    code
}

/// Load PGO call counts from `yevc profile --json` output
/// (`{"summary":[{"fn":...,"calls":N},...]}`).
fn load_pgo(path: &str) -> Result<std::collections::HashMap<String, u64>, String> {
    let text = std::fs::read_to_string(path)
        .map_err(|e| format!("cannot read PGO profile {path}: {e}"))?;
    let mut out = std::collections::HashMap::new();
    // Minimal scan of the summary entries; the format is ours.
    let mut rest = match text.find("\"summary\"") {
        Some(at) => &text[at..],
        None => text.as_str(),
    };
    while let Some(at) = rest.find("\"fn\":\"") {
        rest = &rest[at + 6..];
        let Some(end) = rest.find('"') else { break };
        let name = &rest[..end];
        let Some(cat) = rest.find("\"calls\":") else {
            break;
        };
        let digits: String = rest[cat + 8..]
            .chars()
            .take_while(|c| c.is_ascii_digit())
            .collect();
        if let Ok(n) = digits.parse::<u64>() {
            out.insert(name.to_string(), n);
        }
        rest = &rest[end..];
    }
    if out.is_empty() {
        return Err(format!(
            "no call counts in PGO profile {path} (expected `yevc profile --json` output)"
        ));
    }
    Ok(out)
}

fn build(module: &yir::YirModule, output: &str, use_cc: bool, quiet: bool) -> ExitCode {
    build_ex(module, output, use_cc, quiet, false, &[])
}

fn build_ex(
    module: &yir::YirModule,
    output: &str,
    use_cc: bool,
    quiet: bool,
    strip: bool,
    debug: &[assembler::DebugFn],
) -> ExitCode {
    if use_cc {
        return build_cc(module, output, quiet);
    }
    // YEV assembler + linker: static ELF, syscall runtime, no libc.
    // exit_group (231), not exit (60): when main returns, detached
    // spawned tasks do not outlive the process or clobber its exit
    // code — matching the libc linker's return-from-main.
    let mut asm = String::from(
        "    .text\n    .globl _start\n_start:\n    mov [rip + yev_stack_base], rsp\n    call yev_rt_ignore_sigpipe\n    call yev_gc_init_main\n    mov rax, [rsp]\n    mov [rip + yev_argc], rax\n    lea rax, [rsp + 8]\n    mov [rip + yev_argv], rax\n    call main\n    mov rdi, rax\n    mov rax, 231\n    syscall\n",
    );
    asm.push_str(&codegen::emit_asm(module, codegen::Runtime::Syscall));
    let assembled = match assembler::assemble(&asm) {
        Ok(a) => a,
        Err(e) => {
            eprintln!("yevc: assembler error: {e}");
            return ExitCode::from(2);
        }
    };
    let elf = match assembler::link_elf_opts(&assembled, "_start", strip, debug) {
        Ok(e) => e,
        Err(e) => {
            eprintln!("yevc: linker error: {e}");
            return ExitCode::from(2);
        }
    };
    if let Err(e) = std::fs::write(output, elf) {
        eprintln!("yevc: cannot write {output}: {e}");
        return ExitCode::from(2);
    }
    #[cfg(unix)]
    {
        use std::os::unix::fs::PermissionsExt;
        let _ = std::fs::set_permissions(output, std::fs::Permissions::from_mode(0o755));
    }
    if !quiet {
        println!("built: {output}");
    }
    ExitCode::SUCCESS
}

fn build_cc(module: &yir::YirModule, output: &str, quiet: bool) -> ExitCode {
    let asm = codegen::emit_asm(module, codegen::Runtime::Libc);
    // Unique temp file that does not follow a pre-planted symlink.
    let mut tmp = None;
    for attempt in 0..100u32 {
        let candidate =
            std::env::temp_dir().join(format!("yevc-{}-{attempt}.s", std::process::id()));
        match std::fs::OpenOptions::new()
            .write(true)
            .create_new(true)
            .open(&candidate)
        {
            Ok(mut f) => {
                use std::io::Write;
                if let Err(e) = f.write_all(asm.as_bytes()) {
                    eprintln!("yevc: cannot write temporary assembly: {e}");
                    let _ = std::fs::remove_file(&candidate);
                    return ExitCode::from(2);
                }
                tmp = Some(candidate);
                break;
            }
            Err(e) if e.kind() == std::io::ErrorKind::AlreadyExists => continue,
            Err(e) => {
                eprintln!("yevc: cannot write temporary assembly: {e}");
                return ExitCode::from(2);
            }
        }
    }
    let Some(tmp) = tmp else {
        eprintln!("yevc: cannot create a unique temporary file");
        return ExitCode::from(2);
    };
    let status = std::process::Command::new("cc")
        .arg(&tmp)
        .arg("-o")
        .arg(output)
        .arg("-lm")
        .status();
    let _ = std::fs::remove_file(&tmp);
    match status {
        Ok(s) if s.success() => {
            if !quiet {
                println!("built: {output}");
            }
            ExitCode::SUCCESS
        }
        Ok(s) => {
            eprintln!("yevc: assembler/linker failed with {s}");
            ExitCode::from(2)
        }
        Err(e) => {
            eprintln!("yevc: cannot run cc: {e}");
            ExitCode::from(2)
        }
    }
}

fn cmd_new(name: &str) -> ExitCode {
    let dir = std::path::Path::new(name);
    let base = dir
        .file_name()
        .map(|n| n.to_string_lossy().to_string())
        .unwrap_or_default();
    if !tools::valid_package_name(&base)
        || dir
            .components()
            .any(|c| matches!(c, std::path::Component::ParentDir))
    {
        eprintln!("yevc: invalid project name `{name}` (use letters, digits, `-`, `_`; no `..`)");
        return ExitCode::from(2);
    }
    if dir.exists() {
        eprintln!("yevc: {name} already exists");
        return ExitCode::from(1);
    }
    let create = (|| -> std::io::Result<()> {
        std::fs::create_dir_all(dir.join("src"))?;
        std::fs::create_dir_all(dir.join("tests"))?;
        std::fs::write(
            dir.join("yev.toml"),
            format!(
                "[package]\nname = \"{base}\"\nversion = \"0.1.0\"\nentry = \"src/main.yev\"\n\n[dependencies]\n"
            ),
        )?;
        std::fs::write(
            dir.join("src/main.yev"),
            "fn main() -> Int {\n    println(\"Hello, YEV\");\n    return 0;\n}\n",
        )?;
        std::fs::write(
            dir.join("tests/hello.yev"),
            "fn main() -> Int {\n    println(\"ok\");\n    return 0;\n}\n",
        )?;
        std::fs::write(dir.join("tests/hello.expected"), "ok\n")?;
        Ok(())
    })();
    match create {
        Ok(()) => {
            println!("created project {name}");
            ExitCode::SUCCESS
        }
        Err(e) => {
            eprintln!("yevc: cannot create project {name}: {e}");
            // Remove the half-created project we just made.
            let _ = std::fs::remove_dir_all(dir);
            ExitCode::from(2)
        }
    }
}

/// Closure24: import seeds (macros and contract/
/// reflection seed) for formatting one file, from
/// the imports resolvable on disk. An unresolved
/// import contributes nothing: formatting still
/// works for a file whose imports do not exist,
/// unless it uses a macro or reflection type from
/// one of them, which then refuses as before.
pub(crate) fn fmt_import_seeds(
    path: &std::path::Path,
    toks: &[lexer::Token],
) -> (Vec<parser::MacroDecl>, parser::ContractSeed, bool) {
    let canonical = path
        .canonicalize()
        .unwrap_or_else(|_| absolute_normalized(path));
    let mut loader = Loader::new();
    loader.root_entry = Some(canonical.clone());
    let bindings = loader.file_bindings(&canonical, toks);
    // Closure28-c: unresolved import flag lets the
    // formatter preserve a macro/reflection type
    // from that import instead of refusing.
    (bindings.macros, bindings.seed, bindings.unresolved_import)
}

fn cmd_fmt(args: &[String]) -> ExitCode {
    let mut path: Option<String> = None;
    let mut check = false;
    let mut write = false;
    for arg in args {
        match arg.as_str() {
            "--check" => check = true,
            "-w" | "--write" => write = true,
            other if other.starts_with('-') => {
                return usage_error(&format!("unknown flag `{other}` for `fmt`"));
            }
            other => {
                if path.is_some() {
                    return usage_error("`fmt` takes exactly one file");
                }
                path = Some(other.to_string());
            }
        }
    }
    if check && write {
        return usage_error("`fmt --check` and `fmt -w` cannot be combined");
    }
    let Some(path) = path else {
        return usage_error("`fmt` takes exactly one file");
    };
    let src = match read_source(&path) {
        Ok(s) => s,
        Err(code) => return code,
    };
    // Format the single file as written: imports stay as statements
    // and need not exist on disk, and no type checking is required.
    // Closure24: imports that do resolve seed the
    // validation parse, so an imported macro or
    // reflection type formats instead of refusing.
    let toks = match lexer::lex(&src) {
        Ok(t) => t,
        Err(errors) => {
            for d in &errors {
                eprintln!("{}", d.render(&path));
            }
            return ExitCode::from(1);
        }
    };
    // Source-preserving parse: metaprogramming forms are kept
    // as written so they format instead of being refused or
    // printed as their expansion.
    let (seeded_macros, seed, unresolved) = fmt_import_seeds(std::path::Path::new(&path), &toks);
    let mut file_parser = parser::Parser::new(toks).for_formatting();
    file_parser.set_source_name(&path);
    file_parser.seed_macros(seeded_macros);
    file_parser.seed_contracts(&seed);
    if unresolved {
        file_parser.tolerate_unknown_meta();
    }
    let prog = match file_parser.parse_program() {
        Ok(p) => p,
        Err(d) => {
            eprintln!("{}", d.render(&path));
            return ExitCode::from(1);
        }
    };
    let formatted = fmt::format_program_with_source(&prog, &src);
    if check {
        if formatted == src {
            println!("ok: {path} is formatted");
            ExitCode::SUCCESS
        } else {
            eprintln!("yevc: {path} is not formatted (run `yevc fmt -w {path}`)");
            ExitCode::from(1)
        }
    } else if write {
        if formatted != src {
            // Write via a sibling temp file + rename so a failure
            // cannot truncate the original; preserve permissions.
            let target = std::path::Path::new(&path);
            let tmp = target.with_extension(format!("yev.fmt-tmp-{}", std::process::id()));
            let perms = std::fs::metadata(target).ok().map(|m| m.permissions());
            let write_result = (|| -> std::io::Result<()> {
                std::fs::write(&tmp, &formatted)?;
                if let Some(perms) = perms {
                    let _ = std::fs::set_permissions(&tmp, perms);
                }
                std::fs::rename(&tmp, target)
            })();
            if let Err(e) = write_result {
                let _ = std::fs::remove_file(&tmp);
                eprintln!("yevc: cannot write {path}: {e}");
                return ExitCode::from(2);
            }
        }
        println!("formatted: {path}");
        ExitCode::SUCCESS
    } else {
        print!("{formatted}");
        ExitCode::SUCCESS
    }
}

/// Closure24: checking an entry before its build
/// script has run. When `path` is the entry of a
/// package declaring `[build] include` (or the file
/// itself names a `generated:` import) and the
/// generated output does not exist yet:
///
/// - with explicit approval (`--allow-build-scripts`
///   on check/lint/doc, or `YEV_ALLOW_BUILD_SCRIPTS=1`)
///   the build scripts run first, exactly as
///   `yevc build`/`test` run them (dependency order,
///   sandbox, permission scan), and checking then
///   sees the generated declarations;
/// - without approval nothing runs, and the error
///   names the package, the script, every missing
///   generated include, its permissions and the
///   sandbox decision, plus the exact remedy —
///   instead of a loader error at a synthetic
///   appended-import line.
///
/// A file that is not a package entry and a package
/// without a build script are untouched. Closure28-c:
/// existing generated output is checked for
/// staleness (manifest, build script or package
/// sources newer than the oldest generated file):
/// stale output is regenerated first under the same
/// explicit approval, and without approval the
/// error names it stale instead of silently
/// checking the old generated declarations.
fn prepare_entry_generated(path: &str, cmd: &str) -> Result<(), ExitCode> {
    let file = std::path::Path::new(path);
    let Ok(canonical) = file.canonicalize() else {
        return Ok(()); // read_source reports it
    };
    let Some(parent) = canonical.parent() else {
        return Ok(());
    };
    let mut cur = Some(parent);
    let mut ctx = None;
    while let Some(dir) = cur {
        if dir.join("yev.toml").is_file() {
            ctx = tools::project_context(dir).ok();
            break;
        }
        cur = dir.parent();
    }
    let Some(ctx) = ctx else {
        return Ok(());
    };
    let manifest = &ctx.manifest;
    let Some(script) = &manifest.build_script else {
        return Ok(());
    };
    let is_entry = ctx
        .dir
        .join(&manifest.entry)
        .canonicalize()
        .is_ok_and(|entry| entry == canonical);
    let out_dir = ctx
        .dir
        .join("build")
        .join("build-out")
        .join(format!("{}-{}", manifest.name, manifest.version));
    let missing: Vec<&String> = if is_entry {
        manifest
            .build_includes
            .iter()
            .filter(|include| !out_dir.join(include).is_file())
            .collect()
    } else {
        Vec::new()
    };
    // Explicit `generated:` imports may sit in a
    // plain file the entry imports, not only in the
    // entry itself; scan the package's source trees.
    let mut package_sources = String::new();
    fn collect_sources(dir: &std::path::Path, depth: usize, out: &mut String) {
        if depth == 0 {
            return;
        }
        if let Ok(entries) = std::fs::read_dir(dir) {
            for entry in entries.flatten() {
                let path = entry.path();
                if path.is_dir() {
                    collect_sources(&path, depth - 1, out);
                } else if path.extension().is_some_and(|e| e == "yev") {
                    if let Ok(src) = std::fs::read_to_string(&path) {
                        out.push_str(&src);
                        out.push('\n');
                    }
                }
            }
        }
    }
    for tree in ["src", "lib"] {
        collect_sources(&ctx.dir.join(tree), 6, &mut package_sources);
    }
    if package_sources.is_empty() {
        package_sources = std::fs::read_to_string(&canonical).unwrap_or_default();
    }
    let names_generated = package_sources.contains("generated:");
    if missing.is_empty() && !names_generated && !is_entry {
        return Ok(());
    }
    // Generated files this check depends on:
    // declared includes plus explicit `generated:`
    // imports, with missing ones noted.
    let mut generated_files: Vec<std::path::PathBuf> = Vec::new();
    let mut any_missing = !missing.is_empty();
    if is_entry {
        for include in &manifest.build_includes {
            generated_files.push(out_dir.join(include));
        }
    }
    for part in package_sources.split("generated:").skip(1) {
        let name: String = part
            .chars()
            .take_while(|c| !matches!(c, '"' | '\'' | ';' | ' ' | '\t' | '\n'))
            .collect();
        if !name.is_empty() {
            let generated = out_dir.join(&name);
            if !generated.is_file() {
                any_missing = true;
            }
            if !generated_files.contains(&generated) {
                generated_files.push(generated);
            }
        }
    }
    if generated_files.is_empty() {
        return Ok(());
    }
    // Closure28-c staleness: the oldest existing
    // generated file against the newest input
    // (manifest, build script, package sources).
    fn mtime(path: &std::path::Path) -> Option<std::time::SystemTime> {
        std::fs::metadata(path).and_then(|m| m.modified()).ok()
    }
    fn newest_source(dir: &std::path::Path, depth: usize) -> Option<std::time::SystemTime> {
        if depth == 0 {
            return None;
        }
        let mut newest: Option<std::time::SystemTime> = None;
        if let Ok(entries) = std::fs::read_dir(dir) {
            for entry in entries.flatten() {
                let path = entry.path();
                let found = if path.is_dir() {
                    newest_source(&path, depth - 1)
                } else if path.extension().is_some_and(|e| e == "yev") {
                    mtime(&path)
                } else {
                    None
                };
                if let Some(found) = found {
                    if newest.is_none_or(|n| found > n) {
                        newest = Some(found);
                    }
                }
            }
        }
        newest
    }
    let oldest_generated = generated_files
        .iter()
        .filter_map(|generated| mtime(generated))
        .min();
    let mut newest_input = mtime(&ctx.dir.join("yev.toml"));
    for input in [
        Some(ctx.dir.join(script)),
        newest_source(&ctx.dir.join("src"), 6).map(|_| ctx.dir.join("src")),
        newest_source(&ctx.dir.join("lib"), 6).map(|_| ctx.dir.join("lib")),
    ]
    .into_iter()
    .flatten()
    {
        let found = if input.is_dir() {
            newest_source(&input, 6)
        } else {
            mtime(&input)
        };
        if let Some(found) = found {
            if newest_input.is_none_or(|n| found > n) {
                newest_input = Some(found);
            }
        }
    }
    let stale = !any_missing
        && match (oldest_generated, newest_input) {
            (Some(generated), Some(input)) => input > generated,
            _ => false,
        };
    if !any_missing && !stale {
        return Ok(());
    }
    if !build_scripts_allowed() {
        eprintln!(
            "yevc: cannot {cmd} {} yet: package `{}` {} declares build script \
             `{script}` and generated output that {}:",
            path,
            manifest.name,
            manifest.version,
            if stale {
                "is stale (the manifest, build script or package sources are newer than it)"
            } else {
                "does not exist"
            }
        );
        if missing.is_empty() {
            eprintln!(
                "yevc:   a `generated:` import in this file (output directory {})",
                out_dir.display()
            );
        }
        for include in &missing {
            eprintln!(
                "yevc:   [build] include `{include}` (expected at {})",
                out_dir.join(include).display()
            );
        }
        eprintln!(
            "yevc: build script permissions: {}; sandbox: {}",
            if manifest.build_permissions.is_empty() {
                "log, storage-write (default)".to_string()
            } else {
                manifest.build_permissions.join(", ")
            },
            build_sandbox_caps()
                .describe(manifest.build_permissions.iter().any(|p| p == "network"))
        );
        eprintln!(
            "yevc: re-run as `yevc {cmd} {path} --allow-build-scripts` to run \
             the build script first, or `yevc build {} --allow-build-scripts`, \
             only if you trust this code",
            ctx.dir.display()
        );
        return Err(ExitCode::from(1));
    }
    // Approved: resolve the pinned graph (so a
    // dependency's build script runs too, in
    // dependency order) and run the scripts exactly
    // as build/test do.
    let graph = match tools::resolve_project_graph_pinned(&ctx.dir) {
        Ok((_, graph)) => graph,
        Err(e) => {
            eprintln!(
                "yevc: cannot run the build script of `{}` before {cmd}: {e}",
                manifest.name
            );
            return Err(ExitCode::from(1));
        }
    };
    let targets = vec![(ctx.dir.clone(), manifest.clone())];
    let code = run_build_scripts(&targets, &graph, &[]);
    if code != ExitCode::SUCCESS {
        return Err(code);
    }
    let still_missing: Vec<&String> = missing
        .iter()
        .copied()
        .filter(|include| !out_dir.join(include).is_file())
        .collect();
    if !still_missing.is_empty() {
        eprintln!(
            "yevc: build script `{script}` of `{}` ran but did not produce \
             the declared [build] include file(s): {} (expected in {})",
            manifest.name,
            still_missing
                .iter()
                .map(|i| format!("`{i}`"))
                .collect::<Vec<_>>()
                .join(", "),
            out_dir.display()
        );
        return Err(ExitCode::from(1));
    }
    Ok(())
}

fn cmd_lint(path: &str) -> ExitCode {
    if let Err(code) = prepare_entry_generated(path, "lint") {
        return code;
    }
    let src = match read_source(path) {
        Ok(s) => s,
        Err(code) => return code,
    };
    // Libraries (no `main`) lint fine; their functions are the API.
    match frontend_opts(path, &src, false) {
        Ok(front) => {
            let warnings = tools::lint(&front.prog);
            for w in &warnings {
                let (file, line) = front.file_for_line(w.line);
                println!("{file}:{}:{}: warning: {}", line.max(1), w.col, w.message);
            }
            if warnings.is_empty() {
                println!("ok: no warnings");
                ExitCode::SUCCESS
            } else {
                ExitCode::from(1)
            }
        }
        Err(errors) => {
            print_errors(&errors);
            ExitCode::from(1)
        }
    }
}

fn cmd_doc(path: &str) -> ExitCode {
    if let Err(code) = prepare_entry_generated(path, "doc") {
        return code;
    }
    let src = match read_source(path) {
        Ok(s) => s,
        Err(code) => return code,
    };
    // Libraries (no `main`) document fine.
    match frontend_opts(path, &src, false) {
        Ok(front) => {
            print!("{}", tools::generate_doc(&front.prog, path, &src));
            ExitCode::SUCCESS
        }
        Err(errors) => {
            print_errors(&errors);
            ExitCode::from(1)
        }
    }
}

fn build_entry(entry: &std::path::Path, output: &std::path::Path) -> ExitCode {
    let path = entry.to_string_lossy().to_string();
    let src = match read_source(&path) {
        Ok(s) => s,
        Err(code) => return code,
    };
    let mut front = match frontend(&path, &src) {
        Ok(f) => f,
        Err(errors) => {
            print_errors(&errors);
            return ExitCode::from(1);
        }
    };
    let module = yir::lower(&front.prog, &mut front.checker);
    if let Err(e) = module.verify() {
        eprintln!("yevc: internal error: invalid YIR: {e}");
        return ExitCode::from(2);
    }
    build(&module, &output.to_string_lossy(), false, true)
}

/// Validate a manifest for build/publish; returns an error message.
fn validate_manifest(m: &tools::Manifest, require_declared: bool) -> Result<(), String> {
    tools::validate_manifest_basic(m, require_declared)
}

fn cmd_build_project_features(
    dir: &str,
    quiet: bool,
    locked: bool,
    offline: bool,
    features: &[String],
    allow_default: bool,
) -> ExitCode {
    if offline {
        std::env::set_var("YEV_OFFLINE", "1");
    }
    let dirp = std::path::Path::new(dir);
    // Closure21/22 stage 9: resolve the pinned graph
    // (dev + build + every optional) with the
    // requested features for the build itself, which
    // sees only the normal subset — a dev/build/
    // unenabled-optional package cannot be imported
    // by a normal build, and a dev-requested feature
    // cannot enable an optional in it (resolver-v2).
    // The lock is the canonical pinned graph (default
    // features), so a feature build neither rewrites
    // pin kinds nor finds the lock stale afterwards.
    let (ctx, graph) = match tools::resolve_project_graph_scoped(
        dirp,
        features,
        allow_default,
        tools::GraphOptions::pinned(),
    ) {
        Ok(pair) => pair,
        Err(e) => {
            eprintln!("yevc: {e}");
            return ExitCode::from(1);
        }
    };
    let resolved: Vec<tools::ResolvedPackage> = graph.subset(tools::SCOPE_NORMAL);
    let pinned = match tools::resolve_project_graph_pinned(dirp) {
        Ok((_, pinned)) => pinned,
        Err(e) => {
            eprintln!("yevc: {e}");
            return ExitCode::from(1);
        }
    };
    if let Err(e) = validate_manifest(&ctx.manifest, false) {
        eprintln!("yevc: {e}");
        return ExitCode::from(2);
    }
    if locked {
        match &ctx.lock {
            None => {
                eprintln!(
                    "yevc: --locked but there is no yev.lock in {}; run `yevc lock {dir}` first",
                    ctx.lock_dir.display()
                );
                return ExitCode::from(1);
            }
            Some(lock) => {
                if let Some(reason) = tools::lock_staleness_scoped(&ctx, lock, &pinned) {
                    eprintln!(
                        "yevc: --locked but yev.lock is stale: {reason}; run `yevc lock {dir}` to refresh it"
                    );
                    return ExitCode::from(1);
                }
            }
        }
    }
    // Which packages to build: every member for a workspace root,
    // otherwise just this project/member.
    let is_root = ctx
        .workspace
        .as_ref()
        .is_some_and(|ws| ws.root.canonicalize().ok() == dirp.canonicalize().ok());
    let targets: Vec<(std::path::PathBuf, tools::Manifest)> = match (&ctx.workspace, is_root) {
        (Some(ws), true) => ws.members.clone(),
        _ => vec![(dirp.to_path_buf(), ctx.manifest.clone())],
    };
    // Closure23 stage 9: build scripts run (with
    // explicit approval) before anything compiles, so
    // generated files in build/build-out/ are there
    // for the entry to import.
    let code = run_build_scripts(&targets, &graph, features);
    if code != ExitCode::SUCCESS {
        return code;
    }
    for (target_dir, manifest) in &targets {
        // A workspace-root build checks library members (no `main`)
        // instead of failing them; a direct project build still
        // requires an executable entry.
        let code = build_one_project(target_dir, manifest, &resolved, quiet, is_root);
        if code != ExitCode::SUCCESS {
            return code;
        }
    }
    if !locked {
        let lock_text = match &ctx.workspace {
            Some(ws) => tools::workspace_lockfile_text_scoped(ws, &pinned),
            None => {
                let entry_src = match std::fs::read(dirp.join(&ctx.manifest.entry)) {
                    Ok(bytes) => bytes,
                    Err(e) => {
                        eprintln!("yevc: cannot read entry: {e}");
                        return ExitCode::from(2);
                    }
                };
                tools::lockfile_text_scoped(&ctx.manifest, &entry_src, &pinned)
            }
        };
        let lock_path = ctx.lock_dir.join("yev.lock");
        if let Err(e) = std::fs::write(&lock_path, lock_text) {
            eprintln!("yevc: cannot write {}: {e}", lock_path.display());
            return ExitCode::from(2);
        }
    }
    ExitCode::SUCCESS
}

/// Closure23 stage 9 (spec §15.2 `scripts/plugins`,
/// §14.2 build plugin, §15.3 plugin safety): build
/// scripts. A package declares one with
/// `[package] build = "build.yev"` (or `[build]
/// script` / `[scripts] build`); it is a YEV program
/// whose `pkg:` imports resolve only against the
/// build-dependency subset of the graph, so
/// `[build-dependencies]` finally have the import /
/// code surface they exist for. Execution is never
/// implicit: it requires explicit approval
/// (`--allow-build-scripts` or
/// `YEV_ALLOW_BUILD_SCRIPTS=1`), runs with a cleared
/// environment (only `YEV_BUILD_*` variables, never
/// inherited secrets), in its own output directory
/// (`build/build-out/<name>-<version>`, also
/// `$YEV_BUILD_OUT_DIR`), with stdin closed and a
/// timeout (`YEV_BUILD_SCRIPT_TIMEOUT_MS`, default
/// 60s). Declared `[build] permissions` gate the
/// network / storage-read / env / clock builtin
/// families in the script and its imported build
/// packages (default grant: `log` + `storage-write`
/// for the output directory); `extern` / `unsafe` /
/// device builtins are always refused. Closure23
/// round 2 adds the OS-level sandbox below
/// (Landlock/seccomp/namespaces on Linux, probed and
/// reported by name; honestly absent where the
/// platform provides none). Approval stays explicit
/// either way.
fn build_scripts_allowed() -> bool {
    matches!(
        std::env::var("YEV_ALLOW_BUILD_SCRIPTS").as_deref(),
        Ok("1") | Ok("true")
    )
}

/// Packages whose build script must run for this
/// build, in dependency order (a dependency's script
/// before its dependent's, roots last): the build
/// targets plus every resolved package visible in a
/// normal/dev/build scope that declares one.
/// Optional-only and non-host target packages never
/// run a script on this host.
fn collect_build_scripts(
    targets: &[(std::path::PathBuf, tools::Manifest)],
    graph: &tools::GraphResolution,
) -> Vec<(std::path::PathBuf, tools::Manifest)> {
    let mut all: Vec<(std::path::PathBuf, tools::Manifest)> = Vec::new();
    let same_dir = |all: &[(std::path::PathBuf, tools::Manifest)], dir: &std::path::Path| {
        let key = dir.canonicalize().unwrap_or_else(|_| dir.to_path_buf());
        all.iter()
            .any(|(d, _)| d.canonicalize().unwrap_or_else(|_| d.clone()) == key)
    };
    for pkg in &graph.packages {
        let scopes = graph.scopes_of(pkg);
        if scopes & (tools::SCOPE_NORMAL | tools::SCOPE_DEV | tools::SCOPE_BUILD) == 0 {
            continue;
        }
        if let Ok(manifest) = tools::read_manifest(&pkg.dir) {
            if manifest.build_script.is_some() && !same_dir(&all, &pkg.dir) {
                all.push((pkg.dir.clone(), manifest));
            }
        }
    }
    for (dir, manifest) in targets {
        if manifest.build_script.is_some() && !same_dir(&all, dir) {
            all.push((dir.clone(), manifest.clone()));
        }
    }
    // Dependency order by declared normal/build edges
    // among the collected set; cycles (refused by the
    // resolver for normal edges) fall back to the
    // collected order for the remainder.
    let mut ordered: Vec<(std::path::PathBuf, tools::Manifest)> = Vec::new();
    let mut visiting: Vec<std::path::PathBuf> = Vec::new();
    fn visit(
        index: usize,
        all: &[(std::path::PathBuf, tools::Manifest)],
        ordered: &mut Vec<(std::path::PathBuf, tools::Manifest)>,
        visiting: &mut Vec<std::path::PathBuf>,
    ) {
        let (dir, manifest) = &all[index];
        if ordered.iter().any(|(d, _)| d == dir) || visiting.contains(dir) {
            return;
        }
        visiting.push(dir.clone());
        for (alias, _) in manifest
            .dependencies
            .iter()
            .chain(manifest.build_dependencies.iter())
        {
            let real = manifest.real_dependency_name(alias);
            if let Some(dep_index) = all.iter().position(|(_, m)| m.name == real) {
                if dep_index != index {
                    visit(dep_index, all, ordered, visiting);
                }
            }
        }
        visiting.retain(|d| d != dir);
        ordered.push(all[index].clone());
    }
    for index in 0..all.len() {
        visit(index, &all, &mut ordered, &mut visiting);
    }
    ordered
}

/// Closure23 round 2: OS-level sandbox for build
/// scripts, as far as this platform provides one.
/// On Linux (the platform closable and verifiable
/// here) the script process gets, before it execs:
/// - Landlock (when the kernel offers it): writes
///   confined to the output directory, execute
///   confined to the script binary itself (so the
///   script cannot exec a shell or another program),
///   reads confined to the output directory, the
///   script binary, `/dev/null`/`urandom`/`zero`,
///   and — only with the `storage-read` permission —
///   the package tree and its build packages' trees;
///   TCP bind/connect denied unless `network` is
///   granted (Landlock net rights, ABI 4+); signalling
///   processes outside the sandbox and abstract unix
///   sockets denied (scoped rights, ABI 6+).
/// - A seccomp filter denying the privilege /
///   escape syscall families (mount, ptrace, module
///   loading, bpf, keyring, io_uring, setuid family,
///   setsid/setpgid, namespace entry, …) and, unless
///   `network` is granted, the socket family.
/// - User/mount/IPC/UTS namespaces with the caller's
///   uid/gid mapped to root inside and mount
///   propagation made private, plus a network
///   namespace (no network at all) unless `network`
///   is granted — when unprivileged namespaces are
///   available.
/// - `no_new_privs`, resource limits (CPU tied to
///   the timeout, file size, open files, core dumps
///   off, address space), its own session/process
///   group, and the whole group is killed when the
///   script ends or times out, so a spawned helper
///   cannot outlive the build step.
///
/// What is actually available is probed in a
/// throwaway child (`yevc __build-sandbox-probe`)
/// and reported by name in the approval prompt, the
/// run log and `$YEV_BUILD_SANDBOX`; a layer the
/// probe found available but that then fails to
/// install aborts the spawn (fail closed), a layer
/// the probe found unavailable is named as absent.
/// Closure24 handles the newer Landlock ABIs by
/// name (7 logging flags, 8 TSYNC, 9 RESOLVE_UNIX,
/// 10 quiet-rule attribute) and reports a kernel
/// newer than the known set instead of claiming its
/// rights. On macOS/Windows the decision and
/// reporting layer exists (`sandbox_plan_for`) but
/// no layer is applied until device-tested there:
/// the sandbox is approval + cleared environment +
/// output directory + timeout + permission scan,
/// and it is reported as exactly that. Approval
/// remains a trust decision either way — the
/// sandbox confines the script, it does not make
/// untrusted code safe to approve.
/// Closure24: the newest Landlock ABI whose rights
/// and flags this code handles by name: ABI 7
/// restrict-self logging flags, ABI 8
/// `LANDLOCK_RESTRICT_SELF_TSYNC`, ABI 9
/// `LANDLOCK_ACCESS_FS_RESOLVE_UNIX`, ABI 10 quiet
/// rules (the extended ruleset attribute; quiet is
/// deliberately left off so denials stay in the
/// audit log). A kernel reporting a newer ABI still
/// gets every known right handled; the unknown
/// remainder is reported, never silently claimed
/// (`landlock11~10` in `$YEV_BUILD_SANDBOX`).
const LANDLOCK_KNOWN_ABI: i64 = 10;

#[derive(Clone, Copy, Default)]
struct BuildSandboxCaps {
    landlock_abi: i64,
    seccomp: bool,
    namespaces: bool,
}

impl BuildSandboxCaps {
    fn short(&self) -> String {
        let mut layers: Vec<String> = Vec::new();
        if self.landlock_abi > 0 {
            if self.landlock_abi > LANDLOCK_KNOWN_ABI {
                layers.push(format!(
                    "landlock{}~{}",
                    self.landlock_abi, LANDLOCK_KNOWN_ABI
                ));
            } else {
                layers.push(format!("landlock{}", self.landlock_abi));
            }
        }
        if self.seccomp {
            layers.push("seccomp".to_string());
        }
        if self.namespaces {
            layers.push("namespaces".to_string());
        }
        if layers.is_empty() {
            // Closure24: name the platform decision in
            // the value the script itself can read, so
            // "none" on macOS/Windows is never mistaken
            // for a Linux kernel without Landlock.
            match std::env::consts::OS {
                "macos" => "none-macos-not-applied".to_string(),
                "windows" => "none-windows-not-applied".to_string(),
                _ => "none".to_string(),
            }
        } else {
            layers.join("+")
        }
    }

    fn describe(&self, network_granted: bool) -> String {
        if self.landlock_abi == 0 && !self.seccomp && !self.namespaces {
            return sandbox_plan_for(std::env::consts::OS, *self).decision;
        }
        format!(
            "OS sandbox {} (writes confined to the output directory, \
             execute confined to the script binary, reads confined to \
             the output directory{}; network {}{})",
            self.short(),
            if self.landlock_abi > 0 {
                " and any storage-read package trees"
            } else {
                ""
            },
            if network_granted {
                "allowed by the declared `network` permission"
            } else {
                "denied"
            },
            if self.landlock_abi > LANDLOCK_KNOWN_ABI {
                format!(
                    "; Landlock ABI {} is newer than the known rights set \
                     (ABI {}), so rights introduced after ABI {} are not handled",
                    self.landlock_abi, LANDLOCK_KNOWN_ABI, LANDLOCK_KNOWN_ABI
                )
            } else {
                String::new()
            }
        )
    }
}

/// Closure24: the build-script sandbox decision per
/// platform, in one place, so the approval prompt,
/// the run log, `yevc audit`, `yevc doctor` and
/// `$YEV_BUILD_SANDBOX` all report the same thing.
///
/// - Linux/Android: Landlock/seccomp/namespaces,
///   probed and applied (fail closed).
/// - macOS: the decision is a Seatbelt profile
///   (`macos_seatbelt_profile` generates it: deny by
///   default, writes to the output directory, reads
///   of the output directory / script binary /
///   storage-read trees, network only when granted)
///   applied via `sandbox-exec`. It is **not applied
///   yet**: `sandbox-exec` is deprecated by Apple,
///   its profile language is undocumented, and this
///   machine cannot device-test it, so shipping it
///   untested would claim confinement that may not
///   exist. The generated profile is the reviewed
///   starting point for the macOS device stage.
/// - Windows: the decision is a Job Object
///   (kill-on-close, CPU/memory/process limits —
///   `windows_job_plan`) plus a restricted token /
///   AppContainer for filesystem and network
///   confinement. Also **not applied yet**, for the
///   same reason: no Windows device here to prove
///   the token/ACL behaviour, and a half-applied
///   token that fails open is worse than an honest
///   "not applied".
///
/// Until those device stages, macOS/Windows build
/// scripts get approval + cleared environment +
/// output directory + timeout + permission scan,
/// reported as exactly that everywhere.
struct SandboxPlan {
    platform: &'static str,
    /// Short machine-readable applied-state.
    applied: &'static str,
    /// Human decision text for prompts/audit/doctor.
    decision: String,
}

fn sandbox_plan_for(platform: &str, caps: BuildSandboxCaps) -> SandboxPlan {
    match platform {
        "linux" | "android" => SandboxPlan {
            platform: if platform == "linux" {
                "linux"
            } else {
                "android"
            },
            applied: if caps.landlock_abi > 0 || caps.seccomp || caps.namespaces {
                "landlock-seccomp-namespaces"
            } else {
                "none-probed"
            },
            decision: if caps.landlock_abi > 0 || caps.seccomp || caps.namespaces {
                format!("OS sandbox {} applied (probed)", caps.short())
            } else {
                "no OS sandbox layers probed on this Linux machine \
                 (approval, cleared environment, output directory, \
                 timeout and the permission scan only)"
                    .to_string()
            },
        },
        "macos" => SandboxPlan {
            platform: "macos",
            applied: "none-macos-not-applied",
            decision: "no OS sandbox applied on macOS yet (decision: Seatbelt \
                       profile via sandbox-exec, generated and reported but \
                       not applied until macOS device-tested; approval, \
                       cleared environment, output directory, timeout and \
                       the permission scan only)"
                .to_string(),
        },
        "windows" => SandboxPlan {
            platform: "windows",
            applied: "none-windows-not-applied",
            decision: "no OS sandbox applied on Windows yet (decision: Job \
                       Object limits plus restricted token/AppContainer, \
                       planned and reported but not applied until Windows \
                       device-tested; approval, cleared environment, \
                       output directory, timeout and the permission scan \
                       only)"
                .to_string(),
        },
        _ => SandboxPlan {
            platform: "other",
            applied: "none",
            decision: "no OS sandbox on this platform (approval, cleared \
                       environment, output directory, timeout and the \
                       permission scan only)"
                .to_string(),
        },
    }
}

/// Closure24: the macOS Seatbelt (SBPL) profile the
/// decision above will apply via `sandbox-exec -p`,
/// generated from the same inputs the Linux sandbox
/// takes. Deny by default; the script binary may
/// execute and be read, the output directory is the
/// only writable tree, storage-read trees are
/// read-only, `/dev/null`/`urandom`/`zero` are
/// readable, and network is denied unless granted.
/// Not applied on any platform yet (see
/// `sandbox_plan_for`); unit-tested here so the
/// profile text is reviewed before the device stage,
/// not invented there.
fn macos_seatbelt_profile(
    out_dir: &std::path::Path,
    bin: &std::path::Path,
    read_dirs: &[std::path::PathBuf],
    network_granted: bool,
) -> String {
    fn sbpl_path(path: &std::path::Path) -> String {
        // SBPL string literal: escape backslash and
        // quote so a path cannot break out of the
        // profile and add its own allow rules.
        path.display()
            .to_string()
            .replace('\\', "\\\\")
            .replace('"', "\\\"")
    }
    let mut profile = String::from("(version 1)\n(deny default)\n");
    profile.push_str(&format!(
        "(allow process-exec (literal \"{}\"))\n",
        sbpl_path(bin)
    ));
    profile.push_str("(allow process-fork)\n(allow signal (target self))\n");
    profile.push_str(&format!(
        "(allow file-read* file-write* (subpath \"{}\"))\n",
        sbpl_path(out_dir)
    ));
    profile.push_str(&format!(
        "(allow file-read* (literal \"{}\"))\n",
        sbpl_path(bin)
    ));
    for dir in read_dirs {
        profile.push_str(&format!(
            "(allow file-read* (subpath \"{}\"))\n",
            sbpl_path(dir)
        ));
    }
    for device in ["/dev/null", "/dev/urandom", "/dev/random", "/dev/zero"] {
        profile.push_str(&format!("(allow file-read* (literal \"{device}\"))\n"));
    }
    profile.push_str("(allow file-write* (literal \"/dev/null\"))\n");
    if network_granted {
        profile.push_str("(allow network*)\n");
    } else {
        profile.push_str("(deny network*)\n");
    }
    profile
}

/// Closure24: the Windows Job Object limits the
/// decision above will apply (kill-on-close so
/// helpers cannot outlive the build step, CPU tied
/// to the timeout, memory and active-process caps
/// mirroring the Linux rlimits), as the plan text
/// the reporting layer shows. Filesystem/network
/// confinement needs the restricted token /
/// AppContainer half, which is device-stage work;
/// a Job Object alone confines resources, not
/// paths, and the plan says so.
fn windows_job_plan(timeout_ms: u64, network_granted: bool) -> String {
    format!(
        "windows job-object plan (not applied): kill-on-close, \
         cpu-time-limit={}s, memory-limit=4GiB, active-process-limit=64; \
         filesystem/network confinement via restricted token/AppContainer \
         is the unapplied half (network {})",
        timeout_ms / 1000 + 5,
        if network_granted {
            "allowed by the declared `network` permission"
        } else {
            "to be denied by the AppContainer capability set"
        }
    )
}

/// Probe what sandbox layers this machine actually
/// offers, in a throwaway child process (installing
/// a seccomp filter or unsharing namespaces in
/// `yevc` itself would confine the compiler).
/// Cached; a probe that cannot run reports no
/// layers, honestly, rather than assuming them.
fn build_sandbox_caps() -> BuildSandboxCaps {
    static CAPS: std::sync::OnceLock<BuildSandboxCaps> = std::sync::OnceLock::new();
    *CAPS.get_or_init(|| {
        let Ok(exe) = std::env::current_exe() else {
            return BuildSandboxCaps::default();
        };
        let Ok(output) = std::process::Command::new(exe)
            .arg("__build-sandbox-probe")
            .stdin(std::process::Stdio::null())
            .output()
        else {
            return BuildSandboxCaps::default();
        };
        let text = String::from_utf8_lossy(&output.stdout);
        let mut caps = BuildSandboxCaps::default();
        for field in text.split_whitespace() {
            if let Some((key, value)) = field.split_once('=') {
                match key {
                    "landlock" => caps.landlock_abi = value.parse().unwrap_or(0),
                    "seccomp" => caps.seccomp = value == "1",
                    "namespaces" => caps.namespaces = value == "1",
                    _ => {}
                }
            }
        }
        caps
    })
}

#[cfg(any(target_os = "linux", target_os = "android"))]
mod build_sandbox_linux {
    use super::BuildSandboxCaps;
    use std::os::unix::fs::OpenOptionsExt;
    use std::os::unix::io::AsRawFd;

    extern "C" {
        fn syscall(num: i64, ...) -> i64;
        fn prctl(option: i32, ...) -> i64;
        fn setrlimit(resource: i32, limits: *const Rlimit) -> i32;
        fn unshare(flags: i32) -> i32;
        fn mount(
            source: *const u8,
            target: *const u8,
            fstype: *const u8,
            flags: u64,
            data: *const u8,
        ) -> i32;
        fn setsid() -> i32;
        fn open(path: *const std::ffi::c_char, flags: i32, ...) -> i32;
        fn write(fd: i32, buf: *const std::ffi::c_void, count: usize) -> isize;
        fn close(fd: i32) -> i32;
        fn getuid() -> u32;
        fn getgid() -> u32;
        fn kill(pid: i32, signal: i32) -> i32;
    }

    #[repr(C)]
    struct Rlimit {
        current: u64,
        maximum: u64,
    }

    const SYS_LANDLOCK_CREATE_RULESET: i64 = 444;
    const SYS_LANDLOCK_ADD_RULE: i64 = 445;
    const SYS_LANDLOCK_RESTRICT_SELF: i64 = 446;
    const LANDLOCK_CREATE_RULESET_VERSION: u32 = 1;
    const LANDLOCK_RULE_PATH_BENEATH: i64 = 1;

    // Landlock filesystem access rights.
    const FS_EXECUTE: u64 = 1 << 0;
    const FS_WRITE_FILE: u64 = 1 << 1;
    const FS_READ_FILE: u64 = 1 << 2;
    const FS_READ_DIR: u64 = 1 << 3;
    const FS_REMOVE_DIR: u64 = 1 << 4;
    const FS_REMOVE_FILE: u64 = 1 << 5;
    const FS_MAKE_CHAR: u64 = 1 << 6;
    const FS_MAKE_DIR: u64 = 1 << 7;
    const FS_MAKE_REG: u64 = 1 << 8;
    const FS_MAKE_SOCK: u64 = 1 << 9;
    const FS_MAKE_FIFO: u64 = 1 << 10;
    const FS_MAKE_BLOCK: u64 = 1 << 11;
    const FS_MAKE_SYM: u64 = 1 << 12;
    const FS_REFER: u64 = 1 << 13;
    const FS_TRUNCATE: u64 = 1 << 14;
    const FS_IOCTL_DEV: u64 = 1 << 15;
    // Closure24: pathname unix-socket resolution
    // (ABI 9+). Handled always at ABI 9+, granted
    // nowhere except the output directory when the
    // `network` permission is declared, so a script
    // cannot connect to a host pathname socket
    // (abstract sockets are already scoped at ABI
    // 6+, and the socket family itself is
    // seccomp-denied without `network`).
    const FS_RESOLVE_UNIX: u64 = 1 << 16;
    // Landlock network rights (ABI 4+) and scoped
    // rights (ABI 6+).
    const NET_BIND_TCP: u64 = 1 << 0;
    const NET_CONNECT_TCP: u64 = 1 << 1;
    const SCOPE_ABSTRACT_UNIX_SOCKET: u64 = 1 << 0;
    const SCOPE_SIGNAL: u64 = 1 << 1;

    fn landlock_abi() -> i64 {
        let abi = unsafe {
            syscall(
                SYS_LANDLOCK_CREATE_RULESET,
                std::ptr::null::<u8>(),
                0usize,
                LANDLOCK_CREATE_RULESET_VERSION,
            )
        };
        if abi > 0 {
            abi
        } else {
            0
        }
    }

    fn handled_fs_rights(abi: i64) -> u64 {
        let mut rights = FS_EXECUTE
            | FS_WRITE_FILE
            | FS_READ_FILE
            | FS_READ_DIR
            | FS_REMOVE_DIR
            | FS_REMOVE_FILE
            | FS_MAKE_CHAR
            | FS_MAKE_DIR
            | FS_MAKE_REG
            | FS_MAKE_SOCK
            | FS_MAKE_FIFO
            | FS_MAKE_BLOCK
            | FS_MAKE_SYM;
        if abi >= 2 {
            rights |= FS_REFER;
        }
        if abi >= 3 {
            rights |= FS_TRUNCATE;
        }
        if abi >= 5 {
            rights |= FS_IOCTL_DEV;
        }
        if abi >= 9 {
            rights |= FS_RESOLVE_UNIX;
        }
        rights
    }

    #[repr(C)]
    struct RulesetAttr {
        handled_access_fs: u64,
        handled_access_net: u64,
        scoped: u64,
        // Closure24 (ABI 10): quiet-access fields.
        // Deliberately zero: quiet rules suppress
        // audit logging of denials, and a build
        // script's denied accesses are exactly what
        // the audit log should keep. The extended
        // attribute is passed at ABI 10+ so the
        // layout is handled by name, not by the
        // kernel's smaller-struct tolerance.
        quiet_access_fs: u64,
        quiet_access_net: u64,
        quiet_scoped: u64,
    }

    #[repr(C)]
    struct PathBeneathAttr {
        allowed_access: u64,
        parent_fd: i32,
        reserved: i32,
    }

    /// Create the Landlock ruleset in the parent, so
    /// the child only has to restrict itself to it
    /// between fork and exec.
    fn landlock_ruleset(
        abi: i64,
        network_granted: bool,
        out_dir: &std::path::Path,
        bin: &std::path::Path,
        read_dirs: &[std::path::PathBuf],
        out_writable: bool,
    ) -> Result<i32, String> {
        let attr = RulesetAttr {
            handled_access_fs: handled_fs_rights(abi),
            handled_access_net: if abi >= 4 && !network_granted {
                NET_BIND_TCP | NET_CONNECT_TCP
            } else {
                0
            },
            scoped: if abi >= 6 {
                SCOPE_ABSTRACT_UNIX_SOCKET | SCOPE_SIGNAL
            } else {
                0
            },
            quiet_access_fs: 0,
            quiet_access_net: 0,
            quiet_scoped: 0,
        };
        let attr_size = if abi >= 10 {
            48usize
        } else if abi >= 6 {
            24usize
        } else if abi >= 4 {
            16usize
        } else {
            8usize
        };
        let ruleset_fd = unsafe {
            syscall(
                SYS_LANDLOCK_CREATE_RULESET,
                &attr as *const RulesetAttr,
                attr_size,
                0u32,
            )
        };
        if ruleset_fd < 0 {
            return Err(format!(
                "cannot create the Landlock ruleset (errno {})",
                std::io::Error::last_os_error()
            ));
        }
        let ruleset_fd = ruleset_fd as i32;
        let add_rule = |path: &std::path::Path, allowed: u64| -> Result<(), String> {
            // O_PATH | O_CLOEXEC: a handle for the rule,
            // never readable itself.
            let file = std::fs::OpenOptions::new()
                .read(true)
                .custom_flags(0o10000000 | 0o2000000)
                .open(path)
                .map_err(|e| format!("cannot open {} for the sandbox: {e}", path.display()))?;
            let rule = PathBeneathAttr {
                allowed_access: allowed & handled_fs_rights(abi),
                parent_fd: file.as_raw_fd(),
                reserved: 0,
            };
            let result = unsafe {
                syscall(
                    SYS_LANDLOCK_ADD_RULE,
                    ruleset_fd,
                    LANDLOCK_RULE_PATH_BENEATH,
                    &rule as *const PathBeneathAttr,
                    0u32,
                )
            };
            if result < 0 {
                return Err(format!(
                    "cannot add the Landlock rule for {} (errno {})",
                    path.display(),
                    std::io::Error::last_os_error()
                ));
            }
            Ok(())
        };
        // The output directory: everything a generator
        // needs, except executing what it wrote,
        // creating device nodes, and (closure24,
        // ABI 9+) resolving pathname unix sockets
        // unless `network` is granted.
        let mut out_denied = FS_EXECUTE | FS_MAKE_CHAR | FS_MAKE_BLOCK;
        if !network_granted {
            out_denied |= FS_RESOLVE_UNIX;
        }
        if out_writable {
            add_rule(out_dir, handled_fs_rights(abi) & !out_denied)?;
        } else {
            // Closure batch 33: without a declared
            // `storage-write` permission the output
            // directory is read-only in the sandbox,
            // not merely audit-gated.
            add_rule(out_dir, FS_READ_FILE | FS_READ_DIR)?;
        }
        // The script binary itself: the one file the
        // script may execute (its own re-exec) or read.
        add_rule(bin, FS_EXECUTE | FS_READ_FILE)?;
        for read_dir in read_dirs {
            add_rule(read_dir, FS_READ_FILE | FS_READ_DIR)?;
        }
        // The devices a runtime legitimately touches.
        for (device, allowed) in [
            ("/dev/null", FS_READ_FILE | FS_WRITE_FILE | FS_IOCTL_DEV),
            ("/dev/urandom", FS_READ_FILE),
            ("/dev/random", FS_READ_FILE),
            ("/dev/zero", FS_READ_FILE),
        ] {
            let path = std::path::Path::new(device);
            if path.exists() {
                add_rule(path, allowed)?;
            }
        }
        Ok(ruleset_fd)
    }

    #[repr(C)]
    #[derive(Clone, Copy)]
    struct SockFilter {
        code: u16,
        jt: u8,
        jf: u8,
        k: u32,
    }

    #[repr(C)]
    struct SockFprog {
        len: u16,
        filter: *const SockFilter,
    }

    /// Syscalls a build script never needs, denied
    /// with EPERM: privilege, escape and kernel-surface
    /// families. `execve` is deliberately not here —
    /// the filter is installed before the script
    /// binary itself execs — because Landlock's
    /// execute confinement above is what stops the
    /// script exec'ing anything else. `clone` stays
    /// allowed for the runtime's threads; the process
    /// group kill and the setsid/setpgid denial below
    /// keep helpers from outliving the build step.
    fn denied_syscalls(network_granted: bool) -> Vec<u32> {
        #[cfg(target_arch = "x86_64")]
        let mut denied: Vec<u32> = vec![
            101, // ptrace
            103, // syslog
            105, 106, 113, 114, 117, 119, 122, 123, 126, // setuid family, capset
            109, 112, // setpgid, setsid
            155, 161, 163, 164, 165, 166, 167, 168,
            169, // pivot_root chroot acct settimeofday mount umount2 swapon swapoff reboot
            175, 176, // init_module delete_module
            179, // quotactl
            227, 159, 305, // clock_settime adjtimex clock_adjtime
            246, 320, // kexec_load kexec_file_load
            248, 249, 250, // add_key request_key keyctl
            272, 308, // unshare setns
            298, // perf_event_open
            303, 304, // name_to_handle_at open_by_handle_at
            310, 311, // process_vm_readv/writev
            313, // finit_module
            317, // seccomp (already filtered; no stacking games)
            321, // bpf
            425, 426, 427, // io_uring
            428, 429, 430, 431, 432, 433, 442, // mount API
            444, 445, 446, // landlock (already restricted)
        ];
        #[cfg(target_arch = "aarch64")]
        let mut denied: Vec<u32> = vec![
            39, 40, 41, 51, // umount2 mount pivot_root chroot
            60, // quotactl
            89, 112, 116, 170, 171,
            266, // acct clock_settime syslog settimeofday adjtimex clock_adjtime
            91, 143, 144, 145, 146, 147, 149, 151, 152, // capset setuid family
            97, 268, // unshare setns
            104, 294, // kexec_load kexec_file_load
            105, 106, 273, // init_module delete_module finit_module
            117, // ptrace
            142, 224, 225, // reboot swapon swapoff
            154, 157, // setpgid setsid
            217, 218, 219, // add_key request_key keyctl
            241, // perf_event_open
            264, 265, // name_to_handle_at open_by_handle_at
            270, 271, // process_vm_readv/writev
            277, // seccomp
            280, // bpf
            425, 426, 427, // io_uring
            428, 429, 430, 431, 432, 433, 442, // mount API
            444, 445, 446, // landlock
        ];
        #[cfg(not(any(target_arch = "x86_64", target_arch = "aarch64")))]
        let mut denied: Vec<u32> = Vec::new();
        if !network_granted {
            #[cfg(target_arch = "x86_64")]
            denied.extend([
                41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52, 53, 54, 55, 288,
            ]); // socket family, accept4
            #[cfg(target_arch = "aarch64")]
            denied.extend([
                198, 199, 200, 201, 202, 203, 204, 205, 206, 207, 208, 209, 210, 211, 212, 242,
            ]); // socket family, accept4
        }
        denied
    }

    fn seccomp_filter(network_granted: bool) -> Vec<SockFilter> {
        const BPF_LD_W_ABS: u16 = 0x20;
        const BPF_JMP_JEQ_K: u16 = 0x15;
        const BPF_RET_K: u16 = 0x06;
        const SECCOMP_RET_KILL_PROCESS: u32 = 0x8000_0000;
        const SECCOMP_RET_ERRNO: u32 = 0x0005_0000;
        const SECCOMP_RET_ALLOW: u32 = 0x7fff_0000;
        const EPERM: u32 = 1;
        #[cfg(target_arch = "x86_64")]
        const AUDIT_ARCH: u32 = 0xC000_003E;
        #[cfg(target_arch = "aarch64")]
        const AUDIT_ARCH: u32 = 0xC000_00B7;
        #[cfg(not(any(target_arch = "x86_64", target_arch = "aarch64")))]
        const AUDIT_ARCH: u32 = 0;
        let mut filter = vec![
            // seccomp_data.arch at offset 4; a foreign
            // architecture (32-bit compat syscalls have
            // different numbers) is killed, not guessed.
            SockFilter {
                code: BPF_LD_W_ABS,
                jt: 0,
                jf: 0,
                k: 4,
            },
            SockFilter {
                code: BPF_JMP_JEQ_K,
                jt: 1,
                jf: 0,
                k: AUDIT_ARCH,
            },
            SockFilter {
                code: BPF_RET_K,
                jt: 0,
                jf: 0,
                k: SECCOMP_RET_KILL_PROCESS,
            },
            // seccomp_data.nr at offset 0.
            SockFilter {
                code: BPF_LD_W_ABS,
                jt: 0,
                jf: 0,
                k: 0,
            },
        ];
        for nr in denied_syscalls(network_granted) {
            filter.push(SockFilter {
                code: BPF_JMP_JEQ_K,
                jt: 0,
                jf: 1,
                k: nr,
            });
            filter.push(SockFilter {
                code: BPF_RET_K,
                jt: 0,
                jf: 0,
                k: SECCOMP_RET_ERRNO | EPERM,
            });
        }
        filter.push(SockFilter {
            code: BPF_RET_K,
            jt: 0,
            jf: 0,
            k: SECCOMP_RET_ALLOW,
        });
        filter
    }

    fn install_seccomp(network_granted: bool) -> bool {
        const PR_SET_SECCOMP: i32 = 22;
        const SECCOMP_MODE_FILTER: i64 = 2;
        let filter = seccomp_filter(network_granted);
        if denied_syscalls(network_granted).is_empty() {
            return false;
        }
        let prog = SockFprog {
            len: filter.len() as u16,
            filter: filter.as_ptr(),
        };
        unsafe {
            prctl(
                PR_SET_SECCOMP,
                SECCOMP_MODE_FILTER,
                &prog as *const SockFprog,
            ) == 0
        }
    }

    const CLONE_NEWNS: i32 = 0x0002_0000;
    const CLONE_NEWUTS: i32 = 0x0400_0000;
    const CLONE_NEWIPC: i32 = 0x0800_0000;
    const CLONE_NEWUSER: i32 = 0x1000_0000;
    const CLONE_NEWNET: i32 = 0x4000_0000;

    fn write_proc_file(path: &[u8], contents: &[u8]) -> bool {
        // O_WRONLY
        let fd = unsafe { open(path.as_ptr() as *const std::ffi::c_char, 1) };
        if fd < 0 {
            return false;
        }
        let written = unsafe {
            write(
                fd,
                contents.as_ptr() as *const std::ffi::c_void,
                contents.len(),
            )
        };
        unsafe { close(fd) };
        written == contents.len() as isize
    }

    /// Unshare the namespaces and map the caller's
    /// uid/gid to root inside the user namespace, so
    /// files the script creates in its output
    /// directory are owned by the caller outside.
    fn enter_namespaces(network_granted: bool) -> bool {
        let mut flags = CLONE_NEWUSER | CLONE_NEWNS | CLONE_NEWIPC | CLONE_NEWUTS;
        if !network_granted {
            flags |= CLONE_NEWNET;
        }
        let (uid, gid) = unsafe { (getuid(), getgid()) };
        if unsafe { unshare(flags) } != 0 {
            return false;
        }
        if !write_proc_file(b"/proc/self/setgroups\0", b"deny") {
            return false;
        }
        if !write_proc_file(b"/proc/self/uid_map\0", format!("0 {uid} 1").as_bytes()) {
            return false;
        }
        if !write_proc_file(b"/proc/self/gid_map\0", format!("0 {gid} 1").as_bytes()) {
            return false;
        }
        // Mount propagation private, so nothing the
        // script mounts (mount itself is seccomp-
        // denied, but the namespace is the boundary
        // either way) can propagate back.
        const MS_REC: u64 = 0x4000;
        const MS_PRIVATE: u64 = 0x0004_0000;
        unsafe {
            mount(
                std::ptr::null(),
                c"/".as_ptr() as *const u8,
                std::ptr::null(),
                MS_REC | MS_PRIVATE,
                std::ptr::null(),
            );
        }
        true
    }

    /// The probe child: report what this machine
    /// actually offers, by trying it.
    pub fn probe() -> BuildSandboxCaps {
        let abi = landlock_abi();
        let namespaces = enter_namespaces(false);
        // Seccomp last: the filter denies unshare.
        const PR_SET_NO_NEW_PRIVS: i32 = 38;
        unsafe { prctl(PR_SET_NO_NEW_PRIVS, 1i64) };
        let seccomp = install_seccomp(false);
        BuildSandboxCaps {
            landlock_abi: abi,
            seccomp,
            namespaces,
        }
    }

    /// Everything the child needs between fork and
    /// exec, prepared in the parent.
    pub struct Prepared {
        ruleset_fd: i32,
        filter: Vec<SockFilter>,
        caps: BuildSandboxCaps,
        network_granted: bool,
        cpu_seconds: u64,
        /// Closure24: `landlock_restrict_self` flags
        /// for this kernel's ABI (see `prepare`).
        restrict_flags: u32,
    }

    pub fn prepare(
        caps: BuildSandboxCaps,
        network_granted: bool,
        out_dir: &std::path::Path,
        bin: &std::path::Path,
        read_dirs: &[std::path::PathBuf],
        timeout_ms: u64,
        out_writable: bool,
    ) -> Result<Prepared, String> {
        let ruleset_fd = if caps.landlock_abi > 0 {
            landlock_ruleset(
                caps.landlock_abi,
                network_granted,
                out_dir,
                bin,
                read_dirs,
                out_writable,
            )?
        } else {
            -1
        };
        // Closure24: ABI 7 logging flags and ABI 8
        // TSYNC. LOG_NEW_EXEC_ON keeps denials by
        // the exec'd script binary in the audit log
        // (the default stops logging at exec, which
        // is exactly when the untrusted code starts);
        // TSYNC applies the domain to every thread
        // atomically, so a sibling thread cannot stay
        // outside it. Older kernels get flags=0, as
        // before; an unknown flag would EINVAL, so
        // each bit is gated on the probed ABI.
        const RESTRICT_LOG_NEW_EXEC_ON: u32 = 1 << 1;
        const RESTRICT_TSYNC: u32 = 1 << 3;
        let mut restrict_flags = 0u32;
        if caps.landlock_abi >= 7 {
            restrict_flags |= RESTRICT_LOG_NEW_EXEC_ON;
        }
        if caps.landlock_abi >= 8 {
            restrict_flags |= RESTRICT_TSYNC;
        }
        Ok(Prepared {
            ruleset_fd,
            filter: seccomp_filter(network_granted),
            caps,
            network_granted,
            cpu_seconds: timeout_ms / 1000 + 5,
            restrict_flags,
        })
    }

    impl Prepared {
        /// Install the sandbox in the forked child.
        /// A layer the probe found available that
        /// fails here is an error (fail closed): the
        /// spawn aborts rather than running the script
        /// less confined than reported.
        pub fn install(&self) -> std::io::Result<()> {
            unsafe { setsid() };
            if self.caps.namespaces && !enter_namespaces(self.network_granted) {
                return Err(std::io::Error::from_raw_os_error(1));
            }
            const PR_SET_NO_NEW_PRIVS: i32 = 38;
            unsafe { prctl(PR_SET_NO_NEW_PRIVS, 1i64) };
            // Resource limits: CPU tied to the wall
            // timeout, generated-file size, open files,
            // no core dumps, address space.
            for (resource, limit) in [
                (0, self.cpu_seconds), // RLIMIT_CPU
                (1, 1 << 30),          // RLIMIT_FSIZE
                (4, 0),                // RLIMIT_CORE
                (7, 1024),             // RLIMIT_NOFILE
                (9, 4 << 30),          // RLIMIT_AS
            ] {
                let limits = Rlimit {
                    current: limit,
                    maximum: limit,
                };
                unsafe { setrlimit(resource, &limits) };
            }
            if self.ruleset_fd >= 0 {
                let result = unsafe {
                    syscall(
                        SYS_LANDLOCK_RESTRICT_SELF,
                        self.ruleset_fd,
                        self.restrict_flags,
                    )
                };
                unsafe { close(self.ruleset_fd) };
                if result < 0 {
                    return Err(std::io::Error::last_os_error());
                }
            }
            if self.caps.seccomp {
                const PR_SET_SECCOMP: i32 = 22;
                const SECCOMP_MODE_FILTER: i64 = 2;
                let prog = SockFprog {
                    len: self.filter.len() as u16,
                    filter: self.filter.as_ptr(),
                };
                if unsafe {
                    prctl(
                        PR_SET_SECCOMP,
                        SECCOMP_MODE_FILTER,
                        &prog as *const SockFprog,
                    )
                } != 0
                {
                    return Err(std::io::Error::last_os_error());
                }
            }
            Ok(())
        }
    }

    /// Kill the script's whole process group (it is
    /// a session leader; setsid/setpgid are denied,
    /// so helpers stay in the group).
    pub fn kill_process_group(pid: u32) {
        unsafe { kill(-(pid as i32), 9) };
    }
}

#[cfg(not(any(target_os = "linux", target_os = "android")))]
mod build_sandbox_linux {
    use super::BuildSandboxCaps;

    pub fn probe() -> BuildSandboxCaps {
        BuildSandboxCaps::default()
    }

    pub struct Prepared;

    pub fn prepare(
        _caps: BuildSandboxCaps,
        _network_granted: bool,
        _out_dir: &std::path::Path,
        _bin: &std::path::Path,
        _read_dirs: &[std::path::PathBuf],
        _timeout_ms: u64,
        _out_writable: bool,
    ) -> Result<Prepared, String> {
        Ok(Prepared)
    }

    impl Prepared {
        pub fn install(&self) -> std::io::Result<()> {
            Ok(())
        }
    }

    pub fn kill_process_group(_pid: u32) {}
}

fn run_build_scripts(
    targets: &[(std::path::PathBuf, tools::Manifest)],
    graph: &tools::GraphResolution,
    features: &[String],
) -> ExitCode {
    let scripts = collect_build_scripts(targets, graph);
    if scripts.is_empty() {
        return ExitCode::SUCCESS;
    }
    if !build_scripts_allowed() {
        eprintln!(
            "yevc: this build declares {} build script(s), which run code at build time \
             and need explicit approval (spec §15.2/§15.3):",
            scripts.len()
        );
        for (dir, manifest) in &scripts {
            eprintln!(
                "yevc:   {} {}: {} (permissions: {})",
                manifest.name,
                manifest.version,
                dir.join(manifest.build_script.as_deref().unwrap_or_default())
                    .display(),
                if manifest.build_permissions.is_empty() {
                    "log, storage-write (default)".to_string()
                } else {
                    manifest.build_permissions.join(", ")
                }
            );
        }
        eprintln!(
            "yevc: sandbox: {}",
            build_sandbox_caps().describe(
                scripts
                    .iter()
                    .any(|(_, m)| m.build_permissions.iter().any(|p| p == "network"))
            )
        );
        eprintln!(
            "yevc: re-run with --allow-build-scripts (or YEV_ALLOW_BUILD_SCRIPTS=1) \
             only if you trust this code"
        );
        return ExitCode::from(1);
    }
    for (dir, manifest) in &scripts {
        let code = run_one_build_script(dir, manifest, graph, features);
        if code != ExitCode::SUCCESS {
            return code;
        }
    }
    ExitCode::SUCCESS
}

/// Identifiers in YEV source outside strings and
/// comments, for the build-script permission scan.
/// Closure23 round 2: lexed, not character-scanned,
/// so an identifier inside an f-string expression
/// (`f"{tcp_connect(...)}"`) is seen — the old scan
/// skipped the whole string, interpolation included,
/// which hid exactly the calls the scan exists to
/// gate. A source that does not lex (the scan runs
/// after a successful compile, so this is only a
/// belt-and-braces path) falls back to the character
/// scan.
fn source_identifiers(source: &str) -> Vec<String> {
    fn collect(source: &str, idents: &mut Vec<String>) -> bool {
        let Ok(toks) = lexer::lex(source) else {
            return false;
        };
        for token in toks {
            match token.tok {
                lexer::Tok::Ident(name) => idents.push(name),
                lexer::Tok::Interp(parts) => {
                    for part in parts {
                        if let lexer::InterpPart::Expr(expr, _) = part {
                            if !collect(&expr, idents) {
                                idents.extend(source_identifiers_fallback(&expr));
                            }
                        }
                    }
                }
                _ => {}
            }
        }
        true
    }
    let mut idents = Vec::new();
    if collect(source, &mut idents) {
        idents
    } else {
        source_identifiers_fallback(source)
    }
}

fn source_identifiers_fallback(source: &str) -> Vec<String> {
    let chars: Vec<char> = source.chars().collect();
    let mut idents = Vec::new();
    let mut i = 0;
    while i < chars.len() {
        let c = chars[i];
        if c == '/' && chars.get(i + 1) == Some(&'/') {
            while i < chars.len() && chars[i] != '\n' {
                i += 1;
            }
        } else if c == '/' && chars.get(i + 1) == Some(&'*') {
            // Closure53-a: block comments nest.
            let mut comment_depth = 0usize;
            while i < chars.len() {
                if chars[i] == '/' && chars.get(i + 1) == Some(&'*') {
                    comment_depth += 1;
                    i += 2;
                } else if chars[i] == '*' && chars.get(i + 1) == Some(&'/') {
                    comment_depth -= 1;
                    i += 2;
                    if comment_depth == 0 {
                        break;
                    }
                } else {
                    i += 1;
                }
            }
        } else if c == '"' || c == '\'' {
            let quote = c;
            i += 1;
            while i < chars.len() && chars[i] != quote {
                if chars[i] == '\\' {
                    i += 1;
                }
                i += 1;
            }
            i += 1;
        } else if c.is_ascii_alphabetic() || c == '_' {
            let start = i;
            while i < chars.len() && (chars[i].is_ascii_alphanumeric() || chars[i] == '_') {
                i += 1;
            }
            idents.push(chars[start..i].iter().collect());
        } else {
            i += 1;
        }
    }
    idents
}

/// The permission one identifier needs in a build
/// script: `""` none, `"!"` always refused.
fn build_script_permission_for(name: &str) -> &'static str {
    // Running an external process is never available to a
    // build script or an isolated plugin, builtin or the
    // std/process.yev wrapper family alike.
    if matches!(name, "extern" | "unsafe" | "input")
        || name.starts_with("device_")
        || name.starts_with("proc_")
        || matches!(name, "process_run" | "process_run_with")
    {
        return "!";
    }
    // Closure69-b: process execution is never available
    // to a build script, under any permission grant.
    // The Landlock execute confinement is the second
    // line of defence; this scan is the first, and it
    // must run before the io_/storage-write rule below
    // would classify io_process_run as a file write.
    if name == "io_process_run" || name.starts_with("process_") {
        return "!";
    }
    // Closure23 round 2 audit: the std wrapper
    // families over the socket builtins gate the
    // same way, so importing bundled std/http (which
    // the scan excludes as language library) does
    // not ungate the network call it wraps.
    if name.starts_with("tcp_")
        || name.starts_with("udp_")
        || name.starts_with("net_")
        || name.starts_with("sock_")
        || name.starts_with("http_")
        || name.starts_with("https_")
        || name.starts_with("ws_")
        || name.starts_with("mqtt_")
        || name.starts_with("dns_")
    {
        return "network";
    }
    if matches!(name, "env" | "arg" | "arg_count" | "os_random") {
        return "env";
    }
    if matches!(
        name,
        "time_ms" | "monotonic_ms" | "sleep_ms" | "sleep_cancellable"
    ) {
        return "clock";
    }
    if matches!(
        name,
        "read_file"
            | "io_copy_file"
            | "io_read_file"
            | "io_read_range"
            | "io_list_dir"
            | "io_stat"
            | "io_statvfs"
            | "list_dir"
            | "is_dir"
            | "is_symlink"
            | "file_exists"
    ) {
        return "storage-read";
    }
    if name.starts_with("io_")
        || matches!(
            name,
            "write_file"
                | "append_file"
                | "remove_file"
                | "rename_file"
                | "make_dir"
                | "remove_dir"
                | "fsync_file"
                | "fsync_dir"
                | "file_try_lock"
                | "file_unlock"
        )
    {
        return "storage-write";
    }
    if matches!(name, "print" | "println" | "eprint" | "eprintln") {
        return "log";
    }
    ""
}

/// Every file whose code will run in a build script,
/// for the permission scan: the script, the entry of
/// every build package it imported, and — closure23
/// round 2 — every plain file import reachable from
/// any of those (plain, alias, names and re-export
/// forms, cfg-matching only), every `generated:`
/// import, and the generated files a build package's
/// `[build] include` wires into its entry. Before
/// this the scan covered only the script and package
/// entries, so a build package could hide a network
/// call one plain import deep in its own tree.
/// The one exclusion is the language's own bundled
/// standard library (the `std/` tree beside the
/// `yevc` executable, or one/two levels above it in
/// a build tree): it is not package code, and its
/// units legitimately name the device/network
/// builtins they wrap. A `std/` directory inside the
/// script's package or a build package is package
/// code and is scanned; a copied std tree elsewhere
/// is scanned too (it is indistinguishable from
/// package code, and the sandbox below is the
/// enforcement behind this scan either way).
fn build_script_scan_files(
    dir: &std::path::Path,
    manifest: &tools::Manifest,
    script_path: &std::path::Path,
    front: &Frontend,
) -> Vec<std::path::PathBuf> {
    let canon = |path: &std::path::Path| path.canonicalize().unwrap_or_else(|_| path.to_path_buf());
    // Package trees whose code this is: the script's
    // package and every imported build package.
    let mut package_dirs: Vec<std::path::PathBuf> = vec![canon(dir)];
    for pkg in &front.packages {
        let pkg_dir = canon(&pkg.dir);
        if !package_dirs.contains(&pkg_dir) {
            package_dirs.push(pkg_dir);
        }
    }
    let bundled_std: Vec<std::path::PathBuf> = std::env::current_exe()
        .ok()
        .and_then(|exe| exe.parent().map(|parent| parent.to_path_buf()))
        .map(|exe_dir| {
            [
                exe_dir.join("std"),
                exe_dir.join("../std"),
                exe_dir.join("../../std"),
            ]
            .iter()
            .filter_map(|candidate| candidate.canonicalize().ok())
            .collect()
        })
        .unwrap_or_default();
    let is_bundled_std = |file: &std::path::Path| {
        bundled_std.iter().any(|std_dir| file.starts_with(std_dir))
            && !package_dirs.iter().any(|pkg_dir| file.starts_with(pkg_dir))
    };
    // (package dir, name, version) for resolving a
    // `generated:` import from inside that package.
    let mut owners: Vec<(std::path::PathBuf, String, String)> =
        vec![(canon(dir), manifest.name.clone(), manifest.version.clone())];
    for pkg in &front.packages {
        owners.push((canon(&pkg.dir), pkg.name.clone(), pkg.version.clone()));
    }
    let mut queue: Vec<std::path::PathBuf> = vec![canon(script_path)];
    for pkg in &front.packages {
        queue.push(canon(&pkg.entry));
    }
    let mut seen: Vec<std::path::PathBuf> = Vec::new();
    let mut index = 0;
    while index < queue.len() {
        let file = queue[index].clone();
        index += 1;
        if seen.contains(&file) || is_bundled_std(&file) {
            continue;
        }
        seen.push(file.clone());
        let Ok(source) = std::fs::read_to_string(&file) else {
            continue;
        };
        let importer_dir = file
            .parent()
            .map(|parent| parent.to_path_buf())
            .unwrap_or_else(|| std::path::PathBuf::from("."));
        // A build package entry's `[build] include`
        // generated files run as part of the entry.
        for (pkg_dir, name, version) in &owners {
            if !file.starts_with(pkg_dir) {
                continue;
            }
            if let Ok(pkg_manifest) = tools::read_manifest(pkg_dir) {
                let entry = canon(&pkg_dir.join(&pkg_manifest.entry));
                if entry == file {
                    for include in &pkg_manifest.build_includes {
                        queue.push(canon(
                            &pkg_dir
                                .join("build")
                                .join("build-out")
                                .join(format!("{name}-{version}"))
                                .join(include),
                        ));
                    }
                }
            }
        }
        let Ok(toks) = lexer::lex(&source) else {
            continue;
        };
        for import in scan_imports(&toks) {
            if let Some(cfg) = &import.cfg {
                if !cfg_matches(cfg) {
                    continue;
                }
            }
            if import.rel.starts_with("pkg:") {
                // Build package entries are already
                // queue roots; their own imports are
                // walked from there.
                continue;
            }
            if let Some(generated) = import.rel.strip_prefix("generated:") {
                if let Some((pkg_dir, name, version)) = owners
                    .iter()
                    .filter(|(pkg_dir, _, _)| file.starts_with(pkg_dir))
                    .max_by_key(|(pkg_dir, _, _)| pkg_dir.components().count())
                {
                    queue.push(canon(
                        &pkg_dir
                            .join("build")
                            .join("build-out")
                            .join(format!("{name}-{version}"))
                            .join(generated),
                    ));
                }
                continue;
            }
            queue.push(canon(&importer_dir.join(&import.rel)));
        }
    }
    seen
}

fn run_one_build_script(
    dir: &std::path::Path,
    manifest: &tools::Manifest,
    graph: &tools::GraphResolution,
    features: &[String],
) -> ExitCode {
    let Some(script_rel) = &manifest.build_script else {
        return ExitCode::SUCCESS;
    };
    if let Err(e) = tools::validate_manifest_basic(manifest, false) {
        eprintln!("yevc: {e}");
        return ExitCode::from(2);
    }
    let script_path = dir.join(script_rel);
    if std::fs::symlink_metadata(&script_path)
        .map(|m| m.file_type().is_symlink())
        .unwrap_or(false)
    {
        eprintln!(
            "yevc: build script {} is a symlink; refusing it",
            script_path.display()
        );
        return ExitCode::from(1);
    }
    let script_src = match std::fs::read_to_string(&script_path) {
        Ok(src) => src,
        Err(e) => {
            eprintln!(
                "yevc: cannot read build script {}: {e}",
                script_path.display()
            );
            return ExitCode::from(2);
        }
    };
    let out_dir = dir
        .join("build")
        .join("build-out")
        .join(format!("{}-{}", manifest.name, manifest.version));
    let bin_dir = dir.join("build").join("build-scripts");
    for d in [&out_dir, &bin_dir] {
        if let Err(e) = std::fs::create_dir_all(d) {
            eprintln!("yevc: cannot create {}: {e}", d.display());
            return ExitCode::from(2);
        }
    }
    // Compile with only the build-dependency subset
    // visible to `pkg:` imports.
    let preferred = graph.subset(tools::SCOPE_BUILD);
    BUILD_SCRIPT_BUILD.with(|flag| flag.set(true));
    let front = frontend_opts_preferred(
        &script_path.to_string_lossy(),
        &script_src,
        true,
        &preferred,
    );
    BUILD_SCRIPT_BUILD.with(|flag| flag.set(false));
    let mut front = match front {
        Ok(front) => front,
        Err(errors) => {
            print_errors(&errors);
            eprintln!(
                "yevc: build script of {} {} does not compile",
                manifest.name, manifest.version
            );
            return ExitCode::from(1);
        }
    };
    // Permission scan over the script, the build
    // packages it imported and every plain/generated
    // file import reachable from them (closure23
    // round 2; only the bundled std tree beside the
    // executable is excluded — see
    // `build_script_scan_files`).
    let mut granted: Vec<&str> = vec!["log", "storage-write"];
    for permission in &manifest.build_permissions {
        if !granted.contains(&permission.as_str()) {
            granted.push(permission.as_str());
        }
    }
    let scan_files = build_script_scan_files(dir, manifest, &script_path, &front);
    for file in &scan_files {
        let Ok(source) = std::fs::read_to_string(file) else {
            continue;
        };
        for ident in source_identifiers(&source) {
            let needed = build_script_permission_for(&ident);
            if needed == "!" {
                eprintln!(
                    "yevc: build script of {} {} uses `{ident}` ({}), which is always \
                     refused in a build script",
                    manifest.name,
                    manifest.version,
                    file.display()
                );
                return ExitCode::from(1);
            }
            if !needed.is_empty() && !granted.contains(&needed) {
                eprintln!(
                    "yevc: build script of {} {} uses `{ident}` ({}), which needs the \
                     `{needed}` permission; declare it in [build] permissions in yev.toml \
                     (granted: {})",
                    manifest.name,
                    manifest.version,
                    file.display(),
                    granted.join(", ")
                );
                return ExitCode::from(1);
            }
        }
    }
    let module = yir::lower(&front.prog, &mut front.checker);
    if let Err(e) = module.verify() {
        eprintln!("yevc: internal error: invalid YIR: {e}");
        return ExitCode::from(2);
    }
    let bin = bin_dir.join(format!("{}-{}", manifest.name, manifest.version));
    let code = build(&module, &bin.to_string_lossy(), false, true);
    if code != ExitCode::SUCCESS {
        return code;
    }
    let out_abs = out_dir.canonicalize().unwrap_or_else(|_| out_dir.clone());
    let dir_abs = dir.canonicalize().unwrap_or_else(|_| dir.to_path_buf());
    let timeout_ms: u64 = std::env::var("YEV_BUILD_SCRIPT_TIMEOUT_MS")
        .ok()
        .and_then(|v| v.parse().ok())
        .filter(|v| *v > 0)
        .unwrap_or(60_000);
    let stdout_path = bin_dir.join(format!("{}-{}.out", manifest.name, manifest.version));
    let stderr_path = bin_dir.join(format!("{}-{}.err", manifest.name, manifest.version));
    let (Ok(stdout_file), Ok(stderr_file)) = (
        std::fs::File::create(&stdout_path),
        std::fs::File::create(&stderr_path),
    ) else {
        eprintln!(
            "yevc: cannot create build script output files in {}",
            bin_dir.display()
        );
        return ExitCode::from(2);
    };
    // Closure23 round 2: prepare the OS sandbox
    // (Landlock ruleset created here, installed in
    // the child between fork and exec; see
    // `BuildSandboxCaps`). Reads beyond the output
    // directory exist only with `storage-read`, and
    // then only the package tree and its build
    // packages' trees.
    let sandbox_caps = build_sandbox_caps();
    let network_granted = granted.contains(&"network");
    let read_dirs: Vec<std::path::PathBuf> = if granted.contains(&"storage-read") {
        let mut dirs = vec![dir_abs.clone()];
        for pkg in &front.packages {
            let pkg_dir = pkg.dir.canonicalize().unwrap_or_else(|_| pkg.dir.clone());
            if !dirs.contains(&pkg_dir) {
                dirs.push(pkg_dir);
            }
        }
        dirs
    } else {
        Vec::new()
    };
    let sandbox = match build_sandbox_linux::prepare(
        sandbox_caps,
        network_granted,
        &out_abs,
        &bin,
        &read_dirs,
        timeout_ms,
        true,
    ) {
        Ok(sandbox) => sandbox,
        Err(e) => {
            eprintln!(
                "yevc: cannot prepare the build script sandbox for {} {}: {e}",
                manifest.name, manifest.version
            );
            return ExitCode::from(2);
        }
    };
    let mut command = std::process::Command::new(&bin);
    command
        .current_dir(&out_abs)
        .env_clear()
        .env("YEV_BUILD_OUT_DIR", &out_abs)
        .env("YEV_BUILD_MANIFEST_DIR", &dir_abs)
        .env("YEV_BUILD_PACKAGE_NAME", &manifest.name)
        .env("YEV_BUILD_PACKAGE_VERSION", &manifest.version)
        .env(
            "YEV_BUILD_TARGET",
            if cfg!(target_os = "windows") {
                "windows"
            } else if cfg!(target_os = "macos") {
                "macos"
            } else if cfg!(target_os = "android") {
                "android"
            } else if cfg!(target_os = "ios") {
                "ios"
            } else {
                "linux"
            },
        )
        .env("YEV_BUILD_FEATURES", features.join(","))
        .env("YEV_BUILD_SANDBOX", sandbox_caps.short())
        .stdin(std::process::Stdio::null())
        .stdout(stdout_file)
        .stderr(stderr_file);
    #[cfg(unix)]
    {
        use std::os::unix::process::CommandExt;
        // SAFETY: the closure only calls the sandbox
        // installer (unshare/prctl/setrlimit/Landlock/
        // seccomp) on data prepared before the fork.
        unsafe {
            command.pre_exec(move || sandbox.install());
        }
    }
    #[cfg(not(unix))]
    let _ = &sandbox;
    let mut child = match command.spawn() {
        Ok(child) => child,
        Err(e) => {
            eprintln!("yevc: cannot run build script {}: {e}", bin.display());
            return ExitCode::from(2);
        }
    };
    let deadline = std::time::Instant::now() + std::time::Duration::from_millis(timeout_ms);
    let status = loop {
        match child.try_wait() {
            Ok(Some(status)) => break Some(status),
            Ok(None) => {
                if std::time::Instant::now() >= deadline {
                    // Kill the whole process group, not
                    // just the script: a helper it
                    // spawned must not outlive the
                    // timeout (setsid is denied, so it
                    // is still in the group).
                    build_sandbox_linux::kill_process_group(child.id());
                    let _ = child.kill();
                    let _ = child.wait();
                    break None;
                }
                std::thread::sleep(std::time::Duration::from_millis(2));
            }
            Err(e) => {
                eprintln!("yevc: build script wait failed: {e}");
                return ExitCode::from(2);
            }
        }
    };
    // A helper the script spawned and left running
    // does not outlive the build step either.
    build_sandbox_linux::kill_process_group(child.id());
    for path in [&stdout_path, &stderr_path] {
        if let Ok(text) = std::fs::read_to_string(path) {
            for line in text.lines().take(200) {
                eprintln!("build script {}: {line}", manifest.name);
            }
        }
    }
    match status {
        None => {
            eprintln!(
                "yevc: build script of {} {} timed out after {timeout_ms}ms and was killed",
                manifest.name, manifest.version
            );
            ExitCode::from(1)
        }
        Some(status) if status.success() => {
            eprintln!(
                "build script {} {}: ok (output in {}; sandbox {})",
                manifest.name,
                manifest.version,
                out_abs.display(),
                sandbox_caps.short()
            );
            ExitCode::SUCCESS
        }
        Some(status) => {
            eprintln!(
                "yevc: build script of {} {} failed ({status})",
                manifest.name, manifest.version
            );
            ExitCode::from(1)
        }
    }
}

/// Compile one project/member entry to `<dir>/build/<name>`.
/// `resolved` is the already-verified dependency graph; packages
/// the loader actually pulls in must agree with it.
fn build_one_project(
    dirp: &std::path::Path,
    manifest: &tools::Manifest,
    resolved: &[tools::ResolvedPackage],
    quiet: bool,
    library_ok: bool,
) -> ExitCode {
    let entry = dirp.join(&manifest.entry);
    let entry_src = match std::fs::read(&entry) {
        Ok(s) => s,
        Err(e) => {
            eprintln!("yevc: cannot read entry {}: {e}", entry.display());
            return ExitCode::from(2);
        }
    };
    let entry_text = String::from_utf8_lossy(&entry_src).to_string();
    let entry_display = entry.to_string_lossy().to_string();
    let front = match frontend_opts_preferred(&entry_display, &entry_text, !library_ok, resolved) {
        Ok(f) => f,
        Err(errors) => {
            print_errors(&errors);
            return ExitCode::from(1);
        }
    };
    for pkg in &front.packages {
        match resolved
            .iter()
            .find(|p| p.name == pkg.name && p.version == pkg.version)
        {
            Some(_) => {}
            None if resolved.iter().any(|p| p.name == pkg.name) => {
                let versions: Vec<&str> = resolved
                    .iter()
                    .filter(|p| p.name == pkg.name)
                    .map(|p| p.version.as_str())
                    .collect();
                eprintln!(
                    "yevc: conflicting versions of `{}`: graph resolved {} but the loader pulled {}",
                    pkg.name,
                    versions.join(", "),
                    pkg.version
                );
                return ExitCode::from(1);
            }
            None => {
                // Imported but not declared in any manifest of the
                // graph: it resolved as "latest", which the lock
                // cannot pin. Refuse so builds stay reproducible.
                eprintln!(
                    "yevc: `{}` is imported but not declared as a dependency in the \
                     importing package's yev.toml; declare it (e.g. `yevc add <project> {}`) \
                     so it is pinned in yev.lock",
                    pkg.name, pkg.name
                );
                return ExitCode::from(1);
            }
        }
    }
    let has_main = front
        .prog
        .items
        .iter()
        .any(|item| matches!(item, ast::Item::Fn(f) if f.name == "main"));
    if library_ok && !has_main {
        if !quiet {
            println!(
                "checked: {} {} (library, no main) in {}",
                manifest.name,
                manifest.version,
                dirp.display()
            );
        }
        return ExitCode::SUCCESS;
    }
    let mut front = front;
    let module = yir::lower(&front.prog, &mut front.checker);
    if let Err(e) = module.verify() {
        eprintln!("yevc: internal error: invalid YIR: {e}");
        return ExitCode::from(2);
    }
    let out_dir = dirp.join("build");
    if let Err(e) = std::fs::create_dir_all(&out_dir) {
        eprintln!("yevc: cannot create {}: {e}", out_dir.display());
        return ExitCode::from(2);
    }
    let output = out_dir.join(&manifest.name);
    build(&module, &output.to_string_lossy(), false, quiet)
}

/// Copy a project tree for publishing. Skips secrets and build
/// output (.env*, .git, build/, target/, keystores) and never
/// follows symlinks.
fn copy_tree(from: &std::path::Path, to: &std::path::Path) -> std::io::Result<()> {
    std::fs::create_dir_all(to)?;
    let mut entries: Vec<_> = std::fs::read_dir(from)?.collect::<Result<_, _>>()?;
    entries.sort_by_key(|e| e.file_name());
    for entry in entries {
        let name = entry.file_name().to_string_lossy().to_string();
        let file_type = entry.file_type()?;
        if file_type.is_symlink()
            || name == ".git"
            || name == "build"
            || name == "target"
            || name == "vendor"
            || name == ".env"
            || name.starts_with(".env.")
            || name.ends_with(".keystore")
            || name.ends_with(".yevkey")
            || name.ends_with(".yevkey.pub")
            || name == "yev-package.json"
            || name == "yev-files.json"
        {
            continue;
        }
        let dest = to.join(&name);
        if file_type.is_dir() {
            copy_tree(&entry.path(), &dest)?;
        } else if file_type.is_file() {
            std::fs::copy(entry.path(), dest)?;
        }
        // sockets/fifos/devices are skipped
    }
    Ok(())
}

fn cmd_publish_args(args: &[String]) -> ExitCode {
    let mut positional: Vec<String> = Vec::new();
    let mut sign_key: Option<String> = None;
    let mut i = 0;
    while i < args.len() {
        match args[i].as_str() {
            "--sign-key" => {
                match args.get(i + 1) {
                    Some(v) => sign_key = Some(v.clone()),
                    None => return usage_error("`publish --sign-key` needs a key file"),
                }
                i += 2;
            }
            other if other.starts_with("--sign-key=") => {
                sign_key = Some(other["--sign-key=".len()..].to_string());
                i += 1;
            }
            other if other.starts_with('-') => {
                return usage_error(&format!("unknown flag `{other}` for `publish`"));
            }
            other => {
                positional.push(other.to_string());
                i += 1;
            }
        }
    }
    if positional.len() != 2 {
        return usage_error(
            "`publish` takes <project-dir> <registry-dir|https://registry> [--sign-key <file>]",
        );
    }
    let sign_key = sign_key
        .or_else(|| std::env::var("YEV_SIGNING_KEY_FILE").ok())
        .filter(|key| !key.is_empty());
    if positional[1].starts_with("https://") || positional[1].starts_with("http://") {
        return cmd_publish_https(&positional[0], &positional[1], sign_key.as_deref());
    }
    cmd_publish(&positional[0], &positional[1], sign_key.as_deref())
}

/// Publish to an https registry: the package must check and be
/// signed (the registry pins owner + signer), the bearer token
/// comes from YEV_REGISTRY_TOKEN (never argv), and the upload
/// goes over TLS with mandatory certificate verification.
fn cmd_publish_https(project: &str, registry: &str, sign_key: Option<&str>) -> ExitCode {
    if registry.starts_with("http://") {
        eprintln!(
            "yevc: refusing to publish over plain http ({registry}); \
             publishing requires an https:// registry"
        );
        return ExitCode::from(2);
    }
    let Some(sign_key) = sign_key else {
        eprintln!(
            "yevc: publishing to a registry requires a signing key: \
             --sign-key <file> or YEV_SIGNING_KEY_FILE (see `yevc keygen`)"
        );
        return ExitCode::from(2);
    };
    let token = std::env::var("YEV_REGISTRY_TOKEN").unwrap_or_default();
    if token.trim().is_empty() {
        eprintln!(
            "yevc: no registry token: set YEV_REGISTRY_TOKEN \
             (created by the operator with `yevc registry token add`)"
        );
        return ExitCode::from(2);
    }
    let dirp = std::path::Path::new(project);
    if !dirp.is_dir() {
        eprintln!("yevc: project directory {project} does not exist");
        return ExitCode::from(2);
    }
    // Closure23: publish the inheritance-resolved
    // manifest; the staged yev.toml is rewritten
    // explicit below.
    let manifest = match tools::project_context(dirp) {
        Ok(ctx) => ctx.manifest,
        Err(e) => {
            eprintln!("yevc: {e}");
            return ExitCode::from(2);
        }
    };
    if let Err(e) =
        validate_manifest(&manifest, true).and_then(|()| tools::validate_publishable(&manifest))
    {
        eprintln!("yevc: {e}");
        return ExitCode::from(2);
    }
    let entry = dirp.join(&manifest.entry);
    let entry_src = match read_source(&entry.to_string_lossy()) {
        Ok(s) => s,
        Err(code) => return code,
    };
    if let Err(errors) = frontend_opts(&entry.to_string_lossy(), &entry_src, false) {
        eprintln!("yevc: package does not check; not publishing:");
        print_errors(&errors);
        return ExitCode::from(1);
    }
    let seed = match tools::load_signing_seed(std::path::Path::new(sign_key)) {
        Ok(seed) => seed,
        Err(e) => {
            eprintln!("yevc: {e}");
            return ExitCode::from(2);
        }
    };
    // Stage a clean copy (secrets/build output skipped, as local
    // publish), sign it, and tar exactly the publishable files.
    let staging = std::env::temp_dir().join(format!(
        "yev-publish-{}-{}",
        std::process::id(),
        tools::fnv_hash(format!("{project}{registry}").as_bytes())
    ));
    let archive = (|| -> Result<Vec<u8>, String> {
        if staging.exists() {
            std::fs::remove_dir_all(&staging).map_err(|e| e.to_string())?;
        }
        copy_tree(dirp, &staging).map_err(|e| e.to_string())?;
        std::fs::write(
            staging.join("yev.toml"),
            tools::publish_manifest_text(dirp)?,
        )
        .map_err(|e| e.to_string())?;
        let files = tools::collect_package_files(&staging, false)?;
        if !files.iter().any(|f| f.path == manifest.entry) {
            return Err(format!(
                "entry {} is not among the publishable files",
                manifest.entry
            ));
        }
        let entry_hash = tools::fnv_hash(entry_src.as_bytes());
        let signature = tools::sign_package(
            &seed,
            &manifest.name,
            &manifest.version,
            &manifest.entry,
            &entry_hash,
            &files,
        );
        let mut entries: Vec<(String, Vec<u8>)> = Vec::new();
        for file in &files {
            let bytes = std::fs::read(staging.join(&file.path)).map_err(|e| e.to_string())?;
            entries.push((file.path.clone(), bytes));
        }
        entries.push((
            "yev-package.json".to_string(),
            tools::package_meta_json(
                &manifest.name,
                &manifest.version,
                &manifest.entry,
                &entry_hash,
                &files,
                Some(&signature),
            )
            .into_bytes(),
        ));
        entries.push((
            "yev-files.json".to_string(),
            format!("{{\"files\":{}}}\n", tools::package_files_json(&files)).into_bytes(),
        ));
        entries.sort_by(|a, b| a.0.cmp(&b.0));
        tools::tar_bytes(&entries)
    })();
    let _ = std::fs::remove_dir_all(&staging);
    let archive = match archive {
        Ok(archive) => archive,
        Err(e) => {
            eprintln!("yevc: publish failed: {e}");
            return ExitCode::from(2);
        }
    };
    match tools::registry_publish_https(
        registry,
        &manifest.name,
        &manifest.version,
        &archive,
        &token,
    ) {
        Ok(message) => {
            println!("{message}");
            ExitCode::SUCCESS
        }
        Err(e) => {
            eprintln!("yevc: {e}");
            ExitCode::from(1)
        }
    }
}

fn cmd_yank_args(args: &[String], yank: bool) -> ExitCode {
    let command = if yank { "yank" } else { "unyank" };
    if args.len() != 3 || args.iter().any(|a| a.starts_with('-')) {
        return usage_error(&format!(
            "`{command}` takes <name> <version> <registry-dir|https://registry>"
        ));
    }
    let (name, version, registry) = (&args[0], &args[1], &args[2]);
    if registry.starts_with("https://") || registry.starts_with("http://") {
        let token = std::env::var("YEV_REGISTRY_TOKEN").unwrap_or_default();
        if token.trim().is_empty() {
            eprintln!(
                "yevc: no registry token: set YEV_REGISTRY_TOKEN \
                 (created by the operator with `yevc registry token add`)"
            );
            return ExitCode::from(2);
        }
        return match tools::registry_yank_https(registry, name, version, yank, &token) {
            Ok(message) => {
                println!("{message}");
                ExitCode::SUCCESS
            }
            Err(e) => {
                eprintln!("yevc: {e}");
                ExitCode::from(1)
            }
        };
    }
    match tools::registry_yank_local(std::path::Path::new(registry), name, version, yank) {
        Ok(message) => {
            println!("{message}");
            ExitCode::SUCCESS
        }
        Err(e) => {
            eprintln!("yevc: {e}");
            ExitCode::from(1)
        }
    }
}

fn cmd_publish(project: &str, registry: &str, sign_key: Option<&str>) -> ExitCode {
    let dirp = std::path::Path::new(project);
    if !dirp.is_dir() {
        eprintln!("yevc: project directory {project} does not exist");
        return ExitCode::from(2);
    }
    // Closure23: publish the inheritance-resolved
    // manifest; the staged yev.toml is rewritten
    // explicit below.
    let manifest = match tools::project_context(dirp) {
        Ok(ctx) => ctx.manifest,
        Err(e) => {
            eprintln!("yevc: {e}");
            return ExitCode::from(2);
        }
    };
    if let Err(e) =
        validate_manifest(&manifest, true).and_then(|()| tools::validate_publishable(&manifest))
    {
        eprintln!("yevc: {e}");
        return ExitCode::from(2);
    }
    // Operator blocklist applies to local publishing too: a
    // blocked name never enters the registry directory.
    match tools::registry_is_blocked(std::path::Path::new(registry), &manifest.name) {
        Ok(true) => {
            eprintln!(
                "yevc: package `{}` is blocked by registry policy in {registry}; \
                 not publishing (unblock with `yevc registry unblock {registry} {}`)",
                manifest.name, manifest.name
            );
            return ExitCode::from(1);
        }
        Ok(false) => {}
        Err(e) => {
            eprintln!("yevc: {e}");
            return ExitCode::from(2);
        }
    }
    // The registry must not live inside the project (publishing would
    // copy the registry into itself).
    let project_abs = dirp
        .canonicalize()
        .unwrap_or_else(|_| absolute_normalized(dirp));
    let registry_abs = std::path::Path::new(registry)
        .canonicalize()
        .unwrap_or_else(|_| absolute_normalized(std::path::Path::new(registry)));
    if registry_abs == project_abs || registry_abs.starts_with(&project_abs) {
        eprintln!(
            "yevc: registry {} is inside the project {}; choose a registry outside the project",
            registry_abs.display(),
            project_abs.display()
        );
        return ExitCode::from(2);
    }
    // The package must check (as a library or program) before it is
    // published; a broken package never reaches the registry.
    let entry = dirp.join(&manifest.entry);
    let entry_src = match read_source(&entry.to_string_lossy()) {
        Ok(s) => s,
        Err(code) => return code,
    };
    if let Err(errors) = frontend_opts(&entry.to_string_lossy(), &entry_src, false) {
        eprintln!("yevc: package does not check; not publishing:");
        print_errors(&errors);
        return ExitCode::from(1);
    }
    let dest = std::path::Path::new(registry)
        .join(&manifest.name)
        .join(&manifest.version);
    if dest.exists() {
        eprintln!(
            "yevc: {} {} already published in this registry",
            manifest.name, manifest.version
        );
        return ExitCode::from(1);
    }
    // Stage beside the destination, then rename into place, so a
    // failed publish leaves no half-copied version behind.
    let staging = std::path::Path::new(registry)
        .join(&manifest.name)
        .join(format!(
            ".staging-{}-{}",
            manifest.version,
            std::process::id()
        ));
    // Load the signing seed before staging anything, so a bad key
    // fails fast and never leaves a half-published package.
    let seed = match sign_key {
        Some(key_path) => match tools::load_signing_seed(std::path::Path::new(key_path)) {
            Ok(seed) => Some(seed),
            Err(e) => {
                eprintln!("yevc: {e}");
                return ExitCode::from(2);
            }
        },
        None => None,
    };
    let entry_hash = tools::fnv_hash(entry_src.as_bytes());
    let mut signed_note = String::new();
    let publish = (|| -> Result<(), String> {
        if staging.exists() {
            std::fs::remove_dir_all(&staging).map_err(|e| e.to_string())?;
        }
        copy_tree(dirp, &staging).map_err(|e| e.to_string())?;
        std::fs::write(
            staging.join("yev.toml"),
            tools::publish_manifest_text(dirp)?,
        )
        .map_err(|e| e.to_string())?;
        let files = tools::collect_package_files(&staging, false)?;
        let signature = seed.as_ref().map(|seed| {
            tools::sign_package(
                seed,
                &manifest.name,
                &manifest.version,
                &manifest.entry,
                &entry_hash,
                &files,
            )
        });
        if let Some(sig) = &signature {
            signed_note = format!(" (signed by {})", tools::key_fingerprint(&sig.public_key));
        }
        let meta = tools::package_meta_json(
            &manifest.name,
            &manifest.version,
            &manifest.entry,
            &entry_hash,
            &files,
            signature.as_ref(),
        );
        std::fs::write(staging.join("yev-package.json"), meta).map_err(|e| e.to_string())?;
        std::fs::write(
            staging.join("yev-files.json"),
            format!("{{\"files\":{}}}\n", tools::package_files_json(&files)),
        )
        .map_err(|e| e.to_string())?;
        std::fs::rename(&staging, &dest).map_err(|e| e.to_string())
    })();
    match publish {
        Ok(()) => {
            println!(
                "published {} {}{} to {}",
                manifest.name,
                manifest.version,
                signed_note,
                dest.display()
            );
            ExitCode::SUCCESS
        }
        Err(e) => {
            let _ = std::fs::remove_dir_all(&staging);
            eprintln!("yevc: publish failed: {e}");
            ExitCode::from(2)
        }
    }
}

/// `yevc registry token add|list|revoke`: operator-side token
/// management. Only SHA-256 hashes are stored; the token text is
/// printed once at creation.
fn cmd_registry_token(args: &[String]) -> ExitCode {
    let mut positional: Vec<&str> = Vec::new();
    let mut owner: Option<&str> = None;
    let mut id: Option<&str> = None;
    let mut i = 0;
    while i < args.len() {
        match args[i].as_str() {
            "--owner" | "--id" => {
                let Some(value) = args.get(i + 1) else {
                    return usage_error(&format!("`registry token {}` takes a value", args[i]));
                };
                if args[i] == "--owner" {
                    owner = Some(value);
                } else {
                    id = Some(value);
                }
                i += 2;
            }
            other if other.starts_with('-') => {
                return usage_error(&format!("unknown flag `{other}` for `registry token`"));
            }
            other => {
                positional.push(other);
                i += 1;
            }
        }
    }
    let (Some(action), Some(registry)) = (positional.first(), positional.get(1)) else {
        return usage_error(
            "`registry token` takes `add|list|revoke <registry-dir> [--owner <name>] [--id <prefix>]`",
        );
    };
    if positional.len() != 2 {
        return usage_error("`registry token` takes exactly an action and a registry directory");
    }
    let registry = std::path::Path::new(registry);
    match *action {
        "add" => {
            let Some(owner) = owner else {
                return usage_error("`registry token add` takes --owner <name>");
            };
            match tools::registry_token_add(registry, owner) {
                Ok(token) => {
                    println!("token for {owner} (shown once; only its SHA-256 is stored):");
                    println!("{token}");
                    println!("give it to the publisher as YEV_REGISTRY_TOKEN; never commit it");
                    ExitCode::SUCCESS
                }
                Err(e) => {
                    eprintln!("yevc: {e}");
                    ExitCode::from(1)
                }
            }
        }
        "list" => match tools::registry_token_list(registry) {
            Ok(tokens) => {
                if tokens.is_empty() {
                    println!("no tokens configured (registry is read-only)");
                }
                for token in &tokens {
                    println!(
                        "{} owner={} created={} {}{}",
                        token.id(),
                        token.owner,
                        token.created,
                        if token.revoked { "revoked" } else { "active" },
                        if token.label.is_empty() {
                            String::new()
                        } else {
                            format!(" label={}", token.label)
                        }
                    );
                }
                ExitCode::SUCCESS
            }
            Err(e) => {
                eprintln!("yevc: {e}");
                ExitCode::from(1)
            }
        },
        "revoke" => {
            let Some(owner) = owner else {
                return usage_error("`registry token revoke` takes --owner <name>");
            };
            match tools::registry_token_revoke(registry, owner, id) {
                Ok(0) => {
                    eprintln!("yevc: no active token matched owner {owner}");
                    ExitCode::from(1)
                }
                Ok(count) => {
                    println!("revoked {count} token(s) for {owner}");
                    ExitCode::SUCCESS
                }
                Err(e) => {
                    eprintln!("yevc: {e}");
                    ExitCode::from(1)
                }
            }
        }
        other => usage_error(&format!(
            "unknown `registry token` action `{other}` (add|list|revoke)"
        )),
    }
}

/// `yevc registry audit <registry-dir>`: verify the hash-chained
/// audit log and print it. Nonzero exit when the chain is broken.
fn cmd_registry_audit(args: &[String]) -> ExitCode {
    if args.len() != 1 || args[0].starts_with('-') {
        return usage_error("`registry audit` takes <registry-dir>");
    }
    match tools::registry_audit_verify(std::path::Path::new(&args[0])) {
        Ok(entries) => {
            for entry in &entries {
                println!(
                    "#{} {} {} {} {} owner={} {} {}",
                    entry.seq,
                    entry.ts,
                    entry.action,
                    entry.package,
                    entry.version,
                    entry.owner,
                    entry.result,
                    entry.detail
                );
            }
            println!(
                "audit log ok: {} entr(ies), hash chain verified",
                entries.len()
            );
            ExitCode::SUCCESS
        }
        Err(e) => {
            eprintln!("yevc: {e}");
            ExitCode::from(1)
        }
    }
}

/// `yevc registry serve <registry-dir> --port <n> --cert <chain.pem>
/// --key <key.pem> [--max-requests <n>]`: serve the live registry
/// over TLS (std/https.yev terminates TLS; publish/yank are
/// authenticated). Clients use YEV_REGISTRY=https://host:port
/// with YEV_REGISTRY_CA_FILE set to the issuing CA (or a
/// system-trusted certificate).
/// Stage-7 registry operator/client commands:
///   registry owner add|remove|transfer <dir|https://…> <package> <owner>
///   registry rotate-signer <dir|https://…> <package> --old-key <f> --new-key <f>
///   registry channel <https://…> <package> <version> <stable|beta|nightly|none>
///   registry advisory <https://…> <package> <version> <id> <severity> <summary> [fixed_in]
///   registry search <dir|https://…> [query]
///   registry audit-head <dir>
/// https mutations take the token from YEV_REGISTRY_TOKEN.
fn cmd_registry_stage7(action: &str, args: &[String]) -> ExitCode {
    let fail = |e: String| {
        eprintln!("yevc: {e}");
        ExitCode::from(1)
    };
    let token = || std::env::var("YEV_REGISTRY_TOKEN").unwrap_or_default();
    match action {
        "owner" => {
            if args.len() != 4 {
                return usage_error(
                    "`registry owner` takes `add|remove|transfer <dir|https://…> <package> <owner>`",
                );
            }
            let (op, registry, package, owner) = (&args[0], &args[1], &args[2], &args[3]);
            if registry.starts_with("https://") || registry.starts_with("http://") {
                let body = format!(
                    "{{\"action\":\"{}\",\"owner\":\"{}\"}}",
                    tools::json_escape(op),
                    tools::json_escape(owner)
                );
                match tools::registry_post_https(
                    registry,
                    &format!("/packages/{package}/owners"),
                    &body,
                    &token(),
                ) {
                    Ok(out) => {
                        println!("{out}");
                        ExitCode::SUCCESS
                    }
                    Err(e) => fail(e),
                }
            } else {
                match tools::registry_owner_local(
                    std::path::Path::new(registry),
                    package,
                    op,
                    owner,
                ) {
                    Ok(out) => {
                        println!("{out}");
                        ExitCode::SUCCESS
                    }
                    Err(e) => fail(e),
                }
            }
        }
        "rotate-signer" => {
            let mut positional: Vec<&str> = Vec::new();
            let mut old_key: Option<&str> = None;
            let mut new_key: Option<&str> = None;
            let mut i = 0;
            while i < args.len() {
                match args[i].as_str() {
                    "--old-key" | "--new-key" => {
                        let Some(value) = args.get(i + 1) else {
                            return usage_error(&format!("`{}` takes a file", args[i]));
                        };
                        if args[i] == "--old-key" {
                            old_key = Some(value);
                        } else {
                            new_key = Some(value);
                        }
                        i += 2;
                    }
                    other if other.starts_with('-') => {
                        return usage_error(&format!(
                            "unknown flag `{other}` for `registry rotate-signer`"
                        ));
                    }
                    other => {
                        positional.push(other);
                        i += 1;
                    }
                }
            }
            let (Some(registry), Some(package), Some(old_key), Some(new_key)) =
                (positional.first(), positional.get(1), old_key, new_key)
            else {
                return usage_error(
                    "`registry rotate-signer` takes `<dir|https://…> <package> --old-key <f> --new-key <f>`",
                );
            };
            let old_seed = match tools::load_signing_seed(std::path::Path::new(old_key)) {
                Ok(seed) => seed,
                Err(e) => return fail(e),
            };
            let new_seed = match tools::load_signing_seed(std::path::Path::new(new_key)) {
                Ok(seed) => seed,
                Err(e) => return fail(e),
            };
            if registry.starts_with("https://") || registry.starts_with("http://") {
                // The old signer is read from the public owners
                // route; both keys sign the rotation message.
                let owners = match tools::registry_get_https(
                    registry,
                    &format!("/packages/{package}/owners"),
                ) {
                    Ok(out) => out,
                    Err(e) => return fail(e),
                };
                let Some(old_signer) = owners
                    .split("\"signer\":\"")
                    .nth(1)
                    .and_then(|rest| rest.split('"').next())
                    .map(str::to_string)
                else {
                    return fail(format!("package `{package}` has no pinned signer"));
                };
                let new_signer = tools::hex_encode(&tools::ed25519_public_key(&new_seed));
                let message = tools::registry_rotation_message(package, &old_signer, &new_signer);
                let body = format!(
                    "{{\"new_signer\":\"{}\",\"old_signature\":\"{}\",\
                     \"new_signature\":\"{}\"}}",
                    new_signer,
                    tools::hex_encode(&tools::ed25519_sign(&old_seed, message.as_bytes())),
                    tools::hex_encode(&tools::ed25519_sign(&new_seed, message.as_bytes()))
                );
                match tools::registry_post_https(
                    registry,
                    &format!("/packages/{package}/rotate-signer"),
                    &body,
                    &token(),
                ) {
                    Ok(out) => {
                        println!("{out}");
                        ExitCode::SUCCESS
                    }
                    Err(e) => fail(e),
                }
            } else {
                match tools::registry_rotate_signer_local(
                    std::path::Path::new(registry),
                    package,
                    &old_seed,
                    &new_seed,
                ) {
                    Ok(out) => {
                        println!("{out}");
                        ExitCode::SUCCESS
                    }
                    Err(e) => fail(e),
                }
            }
        }
        "channel" => {
            if args.len() != 4 {
                return usage_error(
                    "`registry channel` takes `<https://…> <package> <version> <stable|beta|nightly|none>`",
                );
            }
            let body = format!("{{\"channel\":\"{}\"}}", tools::json_escape(&args[3]));
            match tools::registry_post_https(
                &args[0],
                &format!("/packages/{}/{}/channel", args[1], args[2]),
                &body,
                &token(),
            ) {
                Ok(out) => {
                    println!("{out}");
                    ExitCode::SUCCESS
                }
                Err(e) => fail(e),
            }
        }
        "advisory" => {
            if args.len() < 6 || args.len() > 7 {
                return usage_error(
                    "`registry advisory` takes `<https://…> <package> <version> <id> <severity> <summary> [fixed_in]`",
                );
            }
            let body = format!(
                "{{\"id\":\"{}\",\"severity\":\"{}\",\"summary\":\"{}\",\
                 \"fixed_in\":\"{}\"}}",
                tools::json_escape(&args[3]),
                tools::json_escape(&args[4]),
                tools::json_escape(&args[5]),
                tools::json_escape(args.get(6).map(|s| s.as_str()).unwrap_or(""))
            );
            match tools::registry_post_https(
                &args[0],
                &format!("/packages/{}/{}/advisory", args[1], args[2]),
                &body,
                &token(),
            ) {
                Ok(out) => {
                    println!("{out}");
                    ExitCode::SUCCESS
                }
                Err(e) => fail(e),
            }
        }
        "search" => {
            if args.is_empty() || args.len() > 2 {
                return usage_error("`registry search` takes `<dir|https://…> [query]`");
            }
            let query = args.get(1).map(|s| s.as_str()).unwrap_or("");
            if args[0].starts_with("https://") || args[0].starts_with("http://") {
                let encoded: String = query
                    .bytes()
                    .map(|b| {
                        if b.is_ascii_alphanumeric() || matches!(b, b'-' | b'_' | b'.') {
                            (b as char).to_string()
                        } else {
                            format!("%{b:02X}")
                        }
                    })
                    .collect();
                match tools::registry_get_https(&args[0], &format!("/search?q={encoded}")) {
                    Ok(out) => {
                        println!("{out}");
                        ExitCode::SUCCESS
                    }
                    Err(e) => fail(e),
                }
            } else {
                match tools::registry_search_local(std::path::Path::new(&args[0]), query) {
                    Ok(out) => {
                        print!("{out}");
                        ExitCode::SUCCESS
                    }
                    Err(e) => fail(e),
                }
            }
        }
        "block" | "unblock" => {
            if args.len() != 2 {
                return usage_error(
                    "`registry block|unblock` takes <registry-dir> <package> \
                     (operator-local; a hosted registry is blocked on its own host)",
                );
            }
            if args[0].starts_with("https://") || args[0].starts_with("http://") {
                return usage_error(
                    "blocklist is operator-local: run `registry block|unblock` \
                     on the registry host against its directory",
                );
            }
            match tools::registry_block_local(
                std::path::Path::new(&args[0]),
                &args[1],
                action == "block",
            ) {
                Ok(out) => {
                    println!("{out}");
                    ExitCode::SUCCESS
                }
                Err(e) => fail(e),
            }
        }
        "blocked" => {
            if args.len() != 1 {
                return usage_error("`registry blocked` takes <registry-dir>");
            }
            match tools::registry_blocked_names(std::path::Path::new(&args[0])) {
                Ok(names) => {
                    for name in &names {
                        println!("{name}");
                    }
                    if names.is_empty() {
                        println!("(no blocked packages)");
                    }
                    ExitCode::SUCCESS
                }
                Err(e) => fail(e),
            }
        }
        "audit-head" => {
            if args.len() != 1 {
                return usage_error("`registry audit-head` takes <registry-dir>");
            }
            match tools::registry_audit_head(std::path::Path::new(&args[0])) {
                Ok(out) => {
                    print!("{out}");
                    ExitCode::SUCCESS
                }
                Err(e) => fail(e),
            }
        }
        "account" => {
            // Self-service accounts (closure batch 9). The
            // password and the emailed token come from the
            // environment, never a flag (shell history).
            let password = std::env::var("YEV_REGISTRY_PASSWORD").unwrap_or_default();
            let account_token = std::env::var("YEV_REGISTRY_ACCOUNT_TOKEN").unwrap_or_default();
            let totp = std::env::var("YEV_REGISTRY_TOTP").unwrap_or_default();
            let (path, body) = match args {
                [op, registry, username, email] if op == "signup" => {
                    if password.is_empty() {
                        return usage_error(
                            "`registry account signup` needs YEV_REGISTRY_PASSWORD set",
                        );
                    }
                    (
                        (registry.clone(), "/accounts/signup".to_string()),
                        format!(
                            "{{\"username\":\"{}\",\"email\":\"{}\",\"password\":\"{}\"}}",
                            tools::json_escape(username),
                            tools::json_escape(email),
                            tools::json_escape(&password)
                        ),
                    )
                }
                [op, registry, username] if op == "verify" => {
                    if account_token.is_empty() {
                        return usage_error(
                            "`registry account verify` needs YEV_REGISTRY_ACCOUNT_TOKEN \
                             set to the token from the verification email",
                        );
                    }
                    (
                        (registry.clone(), "/accounts/verify".to_string()),
                        format!(
                            "{{\"username\":\"{}\",\"token\":\"{}\"}}",
                            tools::json_escape(username),
                            tools::json_escape(account_token.trim())
                        ),
                    )
                }
                [op, registry, username] if op == "login" => {
                    if password.is_empty() {
                        return usage_error(
                            "`registry account login` needs YEV_REGISTRY_PASSWORD set",
                        );
                    }
                    (
                        (registry.clone(), "/accounts/login".to_string()),
                        format!(
                            "{{\"username\":\"{}\",\"password\":\"{}\",\"totp\":\"{}\"}}",
                            tools::json_escape(username),
                            tools::json_escape(&password),
                            tools::json_escape(totp.trim())
                        ),
                    )
                }
                [op, registry, username] if op == "password-reset" => (
                    (registry.clone(), "/accounts/password-reset".to_string()),
                    format!("{{\"username\":\"{}\"}}", tools::json_escape(username)),
                ),
                _ => {
                    return usage_error(
                        "`registry account` takes `signup <https://…> <username> <email>` | \
                         `verify|login|password-reset <https://…> <username>` \
                         (password in YEV_REGISTRY_PASSWORD, emailed token in \
                         YEV_REGISTRY_ACCOUNT_TOKEN, TOTP in YEV_REGISTRY_TOTP)",
                    )
                }
            };
            let (registry, path) = path;
            match tools::registry_post_https_public(&registry, &path, &body) {
                Ok(out) => {
                    println!("{out}");
                    ExitCode::SUCCESS
                }
                Err(e) => fail(e),
            }
        }
        "witness-init" => {
            if args.len() != 1 || args[0].starts_with("https://") {
                return usage_error(
                    "`registry witness-init` takes <registry-dir> (operator-local; \
                     creates .registry/checkpoint.key)",
                );
            }
            match tools::registry_witness_init(std::path::Path::new(&args[0])) {
                Ok(public) => {
                    println!("checkpoint signer: {public}");
                    println!("announce this key to witnesses; checkpoints are now signed");
                    ExitCode::SUCCESS
                }
                Err(e) => fail(e),
            }
        }
        "checkpoint" => {
            if args.len() != 1 {
                return usage_error("`registry checkpoint` takes <registry-dir|https://…>");
            }
            let result = if args[0].starts_with("https://") || args[0].starts_with("http://") {
                tools::registry_get_https(&args[0], "/transparency/checkpoint")
            } else {
                tools::registry_checkpoint_json(std::path::Path::new(&args[0]))
                    .map(|out| out.trim().to_string())
            };
            match result {
                Ok(out) => {
                    println!("{out}");
                    ExitCode::SUCCESS
                }
                Err(e) => fail(e),
            }
        }
        "witness" => {
            // Independent witnessing: fetch the checkpoint,
            // verify the registry signature when present,
            // cosign the same canonical message with our own
            // key, and post the cosignature back. The
            // registry refuses a cosignature whose head/root
            // do not match its audit log at that entry count.
            let mut positional: Vec<&str> = Vec::new();
            let mut key: Option<&str> = None;
            let mut name = String::new();
            let mut i = 0;
            while i < args.len() {
                match args[i].as_str() {
                    "--key" | "--name" => {
                        let Some(value) = args.get(i + 1) else {
                            return usage_error(&format!("`{}` takes a value", args[i]));
                        };
                        if args[i] == "--key" {
                            key = Some(value);
                        } else {
                            name = value.clone();
                        }
                        i += 2;
                    }
                    other if other.starts_with('-') => {
                        return usage_error(&format!(
                            "unknown flag `{other}` for `registry witness`"
                        ));
                    }
                    other => {
                        positional.push(other);
                        i += 1;
                    }
                }
            }
            let (Some(registry), Some(key)) = (positional.first(), key) else {
                return usage_error(
                    "`registry witness` takes `<https://…> --key <witness.yevkey> [--name <name>]`",
                );
            };
            let seed = match tools::load_signing_seed(std::path::Path::new(key)) {
                Ok(seed) => seed,
                Err(e) => return fail(e),
            };
            let checkpoint = match tools::registry_get_https(registry, "/transparency/checkpoint") {
                Ok(out) => out,
                Err(e) => return fail(e),
            };
            let text_field = |field: &str| -> String {
                checkpoint
                    .split(&format!("\"{field}\":\""))
                    .nth(1)
                    .and_then(|rest| rest.split('"').next())
                    .unwrap_or_default()
                    .to_string()
            };
            let number_field = |field: &str| -> u64 {
                checkpoint
                    .split(&format!("\"{field}\":"))
                    .nth(1)
                    .and_then(|rest| {
                        rest.chars()
                            .take_while(|c| c.is_ascii_digit())
                            .collect::<String>()
                            .parse()
                            .ok()
                    })
                    .unwrap_or(0)
            };
            let entries = number_field("entries");
            let head = text_field("head");
            let root = text_field("root");
            let ts = number_field("ts");
            if head.len() != 64 || root.len() != 64 {
                return fail(format!("registry checkpoint is malformed: {checkpoint}"));
            }
            let message = tools::registry_checkpoint_message(entries, &head, &root, ts);
            if checkpoint.contains("\"signed\":true") {
                let signer = text_field("signer");
                let signature = text_field("signature");
                let verified = tools::hex_decode(&signer)
                    .and_then(|b| b.try_into().ok())
                    .zip(tools::hex_decode(&signature).and_then(|b| b.try_into().ok()))
                    .is_some_and(|(public, sig)| {
                        tools::ed25519_verify(&public, message.as_bytes(), &sig)
                    });
                if !verified {
                    return fail(
                        "registry checkpoint signature does not verify; \
                         refusing to witness it"
                            .to_string(),
                    );
                }
                println!("registry checkpoint signature verified (signer {signer})");
            } else {
                eprintln!(
                    "yevc: warning: registry checkpoint is unsigned; \
                     cosigning the head as fetched"
                );
            }
            let witness = tools::hex_encode(&tools::ed25519_public_key(&seed));
            let body = format!(
                "{{\"entries\":{entries},\"head\":\"{head}\",\"root\":\"{root}\",\
                 \"ts\":{ts},\"witness\":\"{witness}\",\"name\":\"{}\",\
                 \"signature\":\"{}\"}}",
                tools::json_escape(&name),
                tools::hex_encode(&tools::ed25519_sign(&seed, message.as_bytes()))
            );
            match tools::registry_post_https_public(registry, "/transparency/witness", &body) {
                Ok(out) => {
                    println!("witnessed {entries} audit entries at {registry}: {out}");
                    ExitCode::SUCCESS
                }
                Err(e) => fail(e),
            }
        }
        _ => usage_error("unknown registry action (see usage)"),
    }
}

fn cmd_registry(rest: &[String]) -> ExitCode {
    match rest.first().map(|a| a.as_str()) {
        Some("serve") => {}
        Some("token") => return cmd_registry_token(&rest[1..]),
        Some("audit") => return cmd_registry_audit(&rest[1..]),
        Some(
            action @ ("owner" | "rotate-signer" | "channel" | "advisory" | "search"
            | "audit-head" | "block" | "unblock" | "blocked" | "account"
            | "witness-init" | "checkpoint" | "witness"),
        ) => return cmd_registry_stage7(action, &rest[1..]),
        _ => {
            return usage_error(
                "`registry` takes `serve|token|audit|owner|rotate-signer|channel|advisory|search|audit-head|block|unblock|blocked|account|witness-init|checkpoint|witness ...` (see usage)",
            )
        }
    }
    let args = &rest[1..];
    let mut registry: Option<&str> = None;
    let mut port: Option<u16> = None;
    let mut cert: Option<&str> = None;
    let mut key: Option<&str> = None;
    let mut max_requests: u64 = 0;
    let mut i = 0;
    while i < args.len() {
        match args[i].as_str() {
            "--port" | "--cert" | "--key" | "--max-requests" => {
                let Some(value) = args.get(i + 1) else {
                    return usage_error(&format!("`{}` takes a value", args[i]));
                };
                match args[i].as_str() {
                    "--port" => {
                        port = value.parse::<u16>().ok().filter(|p| *p > 0);
                        if port.is_none() {
                            return usage_error("--port takes a port number 1..=65535");
                        }
                    }
                    "--cert" => cert = Some(value),
                    "--key" => key = Some(value),
                    _ => {
                        max_requests = match value.parse::<u64>() {
                            Ok(n) => n,
                            Err(_) => {
                                return usage_error("--max-requests takes a count");
                            }
                        };
                    }
                }
                i += 2;
            }
            other if !other.starts_with('-') && registry.is_none() => {
                registry = Some(other);
                i += 1;
            }
            other => {
                return usage_error(&format!(
                    "unexpected argument `{other}` for `registry serve`"
                ));
            }
        }
    }
    let (Some(registry), Some(port), Some(cert), Some(key)) = (registry, port, cert, key) else {
        return usage_error(
            "`registry serve` takes <registry-dir> --port <n> --cert <chain.pem> --key <key.pem>",
        );
    };
    match tools::registry_serve_tls(
        std::path::Path::new(registry),
        port,
        std::path::Path::new(cert),
        std::path::Path::new(key),
        max_requests,
    ) {
        Ok(()) => ExitCode::SUCCESS,
        Err(e) => {
            eprintln!("yevc: registry serve: {e}");
            ExitCode::from(1)
        }
    }
}

/// `yevc add <project> <name> [<requirement>]`: with no requirement
/// the latest stable version is added as `^<version>` (a
/// prerelease-only package is added exactly); a requirement is
/// recorded as written. The whole graph must resolve with the new
/// dependency before yev.toml or yev.lock are touched.
/// Closure21 stage 9: `yevc add <project> <name>
/// [<requirement>] [--dev] [--optional]
/// [--features a,b] [--no-default-features]` —
/// requesting features on a dependency from the CLI,
/// persisted in yev.toml. The features named are
/// features of the added dependency itself.
fn cmd_add_args(args: &[String]) -> ExitCode {
    let mut positional: Vec<String> = Vec::new();
    let mut section = "dependencies";
    let mut optional: Option<bool> = None;
    let mut features: Vec<String> = Vec::new();
    let mut features_given = false;
    let mut default_features: Option<bool> = None;
    // Closure22 stage 9: `add --path <dir>`,
    // `add <real> --rename <alias>`,
    // `add <alias> --package <real>`, `add --build`.
    let mut path: Option<String> = None;
    let mut rename: Option<String> = None;
    let mut package: Option<String> = None;
    // Closure23 stage 9: `add --target <target>`
    // declares under `[target.<target>.*-dependencies]`
    // (combined with --dev/--build for those classes).
    let mut target: Option<String> = None;
    let mut i = 0;
    while i < args.len() {
        let arg = args[i].as_str();
        let flag_value = |name: &str, i: usize| -> Result<(String, usize), ExitCode> {
            if arg == name {
                match args.get(i + 1) {
                    Some(value) => Ok((value.clone(), i + 2)),
                    None => Err(usage_error(&format!("`add {name}` takes a value"))),
                }
            } else if let Some(value) = arg.strip_prefix(&format!("{name}=")) {
                Ok((value.to_string(), i + 1))
            } else {
                Err(usage_error(&format!("unknown flag `{arg}` for `add`")))
            }
        };
        match arg {
            "--dev" | "--build" => {
                let wanted = if arg == "--dev" {
                    "dev-dependencies"
                } else {
                    "build-dependencies"
                };
                if section != "dependencies" && section != wanted {
                    return usage_error("`add --dev` and `add --build` cannot be combined");
                }
                section = wanted;
            }
            "--optional" => optional = Some(true),
            "--no-optional" => optional = Some(false),
            "--no-default-features" => default_features = Some(false),
            "--default-features" => default_features = Some(true),
            "--features" => {
                features_given = true;
                match parse_features_flag(args, i, "add", &mut features) {
                    Ok(next) => i = next - 1,
                    Err(code) => return code,
                }
            }
            flag if flag.starts_with("--features=") => {
                features_given = true;
                match parse_features_flag(args, i, "add", &mut features) {
                    Ok(next) => i = next - 1,
                    Err(code) => return code,
                }
            }
            "--path" => match flag_value("--path", i) {
                Ok((value, next)) => {
                    path = Some(value);
                    i = next - 1;
                }
                Err(code) => return code,
            },
            flag if flag.starts_with("--path=") => match flag_value("--path", i) {
                Ok((value, next)) => {
                    path = Some(value);
                    i = next - 1;
                }
                Err(code) => return code,
            },
            "--rename" => match flag_value("--rename", i) {
                Ok((value, next)) => {
                    rename = Some(value);
                    i = next - 1;
                }
                Err(code) => return code,
            },
            flag if flag.starts_with("--rename=") => match flag_value("--rename", i) {
                Ok((value, next)) => {
                    rename = Some(value);
                    i = next - 1;
                }
                Err(code) => return code,
            },
            "--package" => match flag_value("--package", i) {
                Ok((value, next)) => {
                    package = Some(value);
                    i = next - 1;
                }
                Err(code) => return code,
            },
            flag if flag.starts_with("--package=") => match flag_value("--package", i) {
                Ok((value, next)) => {
                    package = Some(value);
                    i = next - 1;
                }
                Err(code) => return code,
            },
            "--target" => match flag_value("--target", i) {
                Ok((value, next)) => {
                    target = Some(value);
                    i = next - 1;
                }
                Err(code) => return code,
            },
            flag if flag.starts_with("--target=") => match flag_value("--target", i) {
                Ok((value, next)) => {
                    target = Some(value);
                    i = next - 1;
                }
                Err(code) => return code,
            },
            flag if flag.starts_with('-') && positional.len() < 2 => {
                return usage_error(&format!("unknown flag `{flag}` for `add`"));
            }
            other => positional.push(other.to_string()),
        }
        i += 1;
    }
    // <project> [<name> [<requirement>]]; the name may
    // be omitted with --path (taken from the path
    // package's manifest).
    if positional.is_empty() || positional.len() > 3 || (positional.len() == 1 && path.is_none()) {
        return usage_error(
            "`add` takes <project-dir> [<name> [<requirement>]] [--dev|--build] [--optional] [--features a,b] [--no-default-features] [--path <dir>] [--rename <alias>] [--package <real>] [--target <target>]",
        );
    }
    for feature in &features {
        if !tools::valid_package_name(feature) {
            return usage_error(&format!(
                "`add --features` names features of the added dependency (`{feature}` is not a feature name; use `build/test/run --features dep/feature` for a request on an existing dependency)"
            ));
        }
    }
    cmd_add(
        &positional[0],
        positional.get(1).map(|s| s.as_str()),
        positional.get(2).map(|s| s.as_str()),
        section,
        optional,
        if features_given {
            Some(features.as_slice())
        } else {
            None
        },
        default_features,
        path.as_deref(),
        rename.as_deref(),
        package.as_deref(),
        target.as_deref(),
    )
}

/// Relative path from `from` (a directory) to `to`,
/// both canonicalized by the caller; `None` when they
/// share no prefix component.
fn relative_path(from: &std::path::Path, to: &std::path::Path) -> Option<String> {
    let from_parts: Vec<std::ffi::OsString> = from
        .components()
        .map(|c| c.as_os_str().to_os_string())
        .collect();
    let to_parts: Vec<std::ffi::OsString> = to
        .components()
        .map(|c| c.as_os_str().to_os_string())
        .collect();
    let mut common = 0;
    while common < from_parts.len()
        && common < to_parts.len()
        && from_parts[common] == to_parts[common]
    {
        common += 1;
    }
    if common == 0 {
        return None;
    }
    let mut parts: Vec<String> = Vec::new();
    for _ in common..from_parts.len() {
        parts.push("..".to_string());
    }
    for part in &to_parts[common..] {
        parts.push(part.to_string_lossy().to_string());
    }
    if parts.is_empty() {
        Some(".".to_string())
    } else {
        Some(parts.join("/"))
    }
}

#[allow(clippy::too_many_arguments)]
fn cmd_add(
    project: &str,
    name: Option<&str>,
    requirement: Option<&str>,
    section: &str,
    optional: Option<bool>,
    features: Option<&[String]>,
    default_features: Option<bool>,
    path: Option<&str>,
    rename: Option<&str>,
    package: Option<&str>,
    target: Option<&str>,
) -> ExitCode {
    // Closure23: normalize/validate the target once;
    // the written section header quotes a cfg(...)
    // target as TOML requires.
    let target: Option<String> = match target {
        Some(target) => match tools::validate_target(target) {
            Ok(target) => Some(target),
            Err(e) => {
                eprintln!("yevc: `add --target`: {e}");
                return ExitCode::from(2);
            }
        },
        None => None,
    };
    let section_header: String = match &target {
        Some(target) if target.starts_with("cfg(") => {
            format!("target.'{target}'.{section}")
        }
        Some(target) => format!("target.{target}.{section}"),
        None => section.to_string(),
    };
    if let Some(req) = requirement {
        if tools::requirement_exact(req).is_none() && tools::requirement_dist_tag(req).is_none() {
            if let Err(e) = tools::parse_requirement(req) {
                eprintln!("yevc: {e}");
                return ExitCode::from(2);
            }
        }
    }
    let dirp = std::path::Path::new(project);
    let toml_path = dirp.join("yev.toml");
    let text = match std::fs::read_to_string(&toml_path) {
        Ok(t) => t,
        Err(e) => {
            eprintln!("yevc: cannot read {}: {e}", toml_path.display());
            return ExitCode::from(2);
        }
    };
    let ctx = match tools::project_context(dirp) {
        Ok(ctx) => ctx,
        Err(e) => {
            eprintln!("yevc: {e}");
            return ExitCode::from(2);
        }
    };
    // Closure22: --path resolves relative to the
    // current directory (cargo's form), falling back
    // to relative to the project; the stored path is
    // relative to the project directory when possible
    // so the manifest stays portable.
    let (path_manifest, written_path) = match path {
        Some(path_arg) => {
            let given = std::path::Path::new(path_arg);
            let candidate = if given.is_absolute() || given.join("yev.toml").is_file() {
                given.to_path_buf()
            } else {
                dirp.join(given)
            };
            let manifest = match tools::read_manifest(&candidate) {
                Ok(manifest) => manifest,
                Err(e) => {
                    eprintln!("yevc: cannot add --path {path_arg}: {e}");
                    return ExitCode::from(1);
                }
            };
            let written = match (dirp.canonicalize(), candidate.canonicalize()) {
                (Ok(from), Ok(to)) => relative_path(&from, &to)
                    .unwrap_or_else(|| candidate.to_string_lossy().to_string()),
                _ => path_arg.to_string(),
            };
            (Some(manifest), Some(written))
        }
        None => (None, None),
    };
    // Alias (what yev.toml/imports name) vs real
    // package name (registry/lock):
    //   add real --rename alias
    //   add alias --package real
    //   add [alias] --path dir   (real = dir's name)
    let real_name: String = match (package, &path_manifest, name, rename) {
        (Some(real), _, _, _) => real.to_string(),
        (None, Some(manifest), _, _) => manifest.name.clone(),
        (None, None, Some(name), _) => name.to_string(),
        _ => {
            eprintln!("yevc: `add` needs a package name or --path");
            return ExitCode::from(2);
        }
    };
    let alias: String = match (rename, name) {
        (Some(alias), _) => alias.to_string(),
        (None, Some(name)) => name.to_string(),
        (None, None) => real_name.clone(),
    };
    if !tools::valid_package_name(&alias) || !tools::valid_package_name(&real_name) {
        eprintln!("yevc: invalid package name `{alias}` / `{real_name}`");
        return ExitCode::from(2);
    }
    // A host-matching target dev/build declaration is
    // the plain declaration; adding the other form of
    // the same alias would duplicate it (parse refuses
    // both forms together).
    if section == "dev-dependencies" || section == "build-dependencies" {
        let (plain, target_decls) = if section == "dev-dependencies" {
            (
                &ctx.manifest.dev_dependencies,
                &ctx.manifest.target_dev_dependencies,
            )
        } else {
            (
                &ctx.manifest.build_dependencies,
                &ctx.manifest.target_build_dependencies,
            )
        };
        let host_target = target_decls
            .iter()
            .any(|(t, n, _, _)| n == &alias && tools::host_target_matches(t));
        let plain_only = plain.iter().any(|(n, _)| n == &alias) && !host_target;
        match &target {
            Some(target) if tools::host_target_matches(target) && plain_only => {
                eprintln!(
                    "yevc: `{alias}` is already declared in [{section}]; \
                     a host target declaration would duplicate it"
                );
                return ExitCode::from(2);
            }
            None if host_target => {
                eprintln!(
                    "yevc: `{alias}` is declared for a host target in \
                     [{section}]; use `add --target <target>` to change it"
                );
                return ExitCode::from(2);
            }
            _ => {}
        }
    }
    if let Some(manifest) = &path_manifest {
        if manifest.name != real_name {
            eprintln!(
                "yevc: --path package is `{}` but --package names `{real_name}`",
                manifest.name
            );
            return ExitCode::from(2);
        }
    }
    // A workspace member is added by name against its local version.
    let member_version = ctx
        .locals()
        .into_iter()
        .find(|(n, _)| n == &real_name)
        .and_then(|(_, dir)| tools::read_manifest(&dir).ok())
        .map(|m| m.version);
    let req = match requirement {
        Some(req) => req.to_string(),
        None => match (&path_manifest, &member_version) {
            // Path-only form: no version key written.
            (Some(_), _) => "*".to_string(),
            (None, Some(version)) => format!("^{version}"),
            (None, None) => {
                let versions = match tools::available_versions(&real_name, &ctx.extra) {
                    Ok(v) => v,
                    Err(e) => {
                        eprintln!("yevc: cannot add `{real_name}`: {e}");
                        return ExitCode::from(1);
                    }
                };
                match tools::latest_version(&versions) {
                    Some(latest)
                        if tools::parse_semver(latest).is_some_and(|v| !v.is_prerelease()) =>
                    {
                        format!("^{latest}")
                    }
                    Some(latest) => latest.clone(),
                    None => {
                        eprintln!("yevc: cannot add `{real_name}`: no published versions");
                        return ExitCode::from(1);
                    }
                }
            }
        },
    };
    let already_present = optional.is_none()
        && features.is_none()
        && default_features.is_none()
        && path.is_none()
        && rename.is_none()
        && package.is_none()
        && match &target {
            Some(target) => {
                let decls = match section {
                    "dev-dependencies" => &ctx.manifest.target_dev_dependencies,
                    "build-dependencies" => &ctx.manifest.target_build_dependencies,
                    _ => &ctx.manifest.target_dependencies,
                };
                decls
                    .iter()
                    .any(|(t, n, existing, _)| t == target && n == &alias && *existing == req)
            }
            None => {
                let declared = match section {
                    "dev-dependencies" => &ctx.manifest.dev_dependencies,
                    "build-dependencies" => &ctx.manifest.build_dependencies,
                    _ => &ctx.manifest.dependencies,
                };
                declared
                    .iter()
                    .any(|(n, existing)| n == &alias && *existing == req)
            }
        };
    // Resolve the graph with the new dependency first (even when it
    // is already declared: `add` still verifies the registry and
    // the package integrity); only then write the manifest and
    // refresh the lock.
    let mut roots = ctx.roots();
    for (manifest, manifest_dir) in &mut roots {
        if manifest_dir.canonicalize().ok() == dirp.canonicalize().ok() {
            match &target {
                Some(target) => {
                    let decls = match section {
                        "dev-dependencies" => &mut manifest.target_dev_dependencies,
                        "build-dependencies" => &mut manifest.target_build_dependencies,
                        _ => &mut manifest.target_dependencies,
                    };
                    match decls
                        .iter_mut()
                        .find(|(t, n, _, _)| t == target && n == &alias)
                    {
                        Some(entry) => {
                            entry.2 = req.clone();
                            if let Some(optional) = optional {
                                entry.3 = optional;
                            }
                        }
                        None => decls.push((
                            target.clone(),
                            alias.clone(),
                            req.clone(),
                            optional.unwrap_or(false),
                        )),
                    }
                    // A host-matching target dev/build
                    // declaration also joins the plain
                    // list the graph reads.
                    if tools::host_target_matches(target) && section != "dependencies" {
                        let deps = match section {
                            "dev-dependencies" => &mut manifest.dev_dependencies,
                            _ => &mut manifest.build_dependencies,
                        };
                        match deps.iter_mut().find(|(n, _)| n == &alias) {
                            Some(entry) => entry.1 = req.clone(),
                            None => deps.push((alias.clone(), req.clone())),
                        }
                    }
                }
                None => {
                    let deps = match section {
                        "dev-dependencies" => &mut manifest.dev_dependencies,
                        "build-dependencies" => &mut manifest.build_dependencies,
                        _ => &mut manifest.dependencies,
                    };
                    match deps.iter_mut().find(|(n, _)| n == &alias) {
                        Some(entry) => entry.1 = req.clone(),
                        None => deps.push((alias.clone(), req.clone())),
                    }
                }
            }
            // Rename: alias -> real, or cleared when the
            // alias is the real name.
            manifest.renamed_dependencies.retain(|(a, _)| a != &alias);
            if alias != real_name {
                manifest
                    .renamed_dependencies
                    .push((alias.clone(), real_name.clone()));
            }
            if let Some(written) = &written_path {
                if let Some(target) = &target {
                    let target_paths = match section {
                        "dev-dependencies" => &mut manifest.target_dev_path_dependencies,
                        "build-dependencies" => &mut manifest.target_build_path_dependencies,
                        _ => &mut manifest.target_path_dependencies,
                    };
                    target_paths.retain(|(t, n, _)| !(t == target && n == &alias));
                    target_paths.push((target.clone(), alias.clone(), written.clone()));
                }
                if target
                    .as_ref()
                    .is_none_or(|t| tools::host_target_matches(t))
                {
                    let paths = match section {
                        "dev-dependencies" => &mut manifest.dev_path_dependencies,
                        "build-dependencies" => &mut manifest.build_path_dependencies,
                        _ => &mut manifest.path_dependencies,
                    };
                    paths.retain(|(n, _)| n != &alias);
                    paths.push((alias.clone(), written.clone()));
                }
            }
            // The feature request being added, so
            // resolution verifies it before any file
            // is written (an unknown feature refuses).
            if features.is_some() || default_features.is_some() {
                let requests = match section {
                    "dev-dependencies" => &mut manifest.dev_dep_features,
                    "build-dependencies" => &mut manifest.build_dep_features,
                    _ => &mut manifest.dep_features,
                };
                let entry = (
                    alias.clone(),
                    features.map(|f| f.to_vec()).unwrap_or_default(),
                    default_features.unwrap_or(true),
                    target.clone(),
                );
                match requests
                    .iter_mut()
                    .find(|(n, _, _, decl_target)| n == &alias && decl_target == &target)
                {
                    Some(existing) => *existing = entry,
                    None => requests.push(entry),
                }
            }
            if let Some(optional) = optional {
                if target
                    .as_ref()
                    .is_some_and(|t| !tools::host_target_matches(t))
                    && section != "dependencies"
                {
                    // Non-host target dev/build: the
                    // tuple flag above carries it; the
                    // host optional-name lists stay
                    // host-only.
                } else {
                    let names = match section {
                        "dev-dependencies" => &mut manifest.dev_optional_names,
                        "build-dependencies" => &mut manifest.build_optional_names,
                        _ => &mut manifest.optional_names,
                    };
                    if optional {
                        if !names.iter().any(|n| n == &alias) {
                            names.push(alias.clone());
                        }
                    } else {
                        names.retain(|n| n != &alias);
                    }
                }
            }
        }
    }
    // Closure21/22: add resolves the full pinned
    // graph (the lock it refreshes pins dev, build and
    // optional dependencies too).
    let graph = match tools::resolve_graph_scoped(
        &roots,
        &ctx.extra,
        &ctx.locals(),
        &ctx.pins(),
        &[],
        true,
        tools::GraphOptions::pinned(),
    ) {
        Ok(graph) => graph,
        Err(e) => {
            eprintln!("yevc: cannot add `{alias}` {req}: {e}");
            return ExitCode::from(1);
        }
    };
    let resolved = &graph.packages;
    if let Some(lock) = &ctx.lock {
        if let Err(e) = tools::verify_lock_integrity(lock, resolved) {
            eprintln!("yevc: {e}");
            return ExitCode::from(1);
        }
    }
    let label = match section {
        "dev-dependencies" => "dev-",
        "build-dependencies" => "build-",
        _ => "",
    };
    if already_present {
        println!("{label}dependency {alias} {req} already present");
        return ExitCode::SUCCESS;
    }
    let package_arg: Option<Option<&str>> = if alias != real_name {
        Some(Some(real_name.as_str()))
    } else if rename.is_some() || package.is_some() || path.is_some() {
        Some(None)
    } else {
        None
    };
    let path_arg: Option<Option<&str>> = written_path.as_deref().map(Some);
    let new_text = tools::set_dependency_text_v2(
        &text,
        &alias,
        &req,
        &section_header,
        features,
        optional,
        default_features,
        package_arg,
        path_arg,
    );
    if let Err(e) = std::fs::write(&toml_path, new_text) {
        eprintln!("yevc: cannot write {}: {e}", toml_path.display());
        return ExitCode::from(2);
    }
    // Refresh the lock so the new dependency is pinned immediately.
    match tools::write_lockfile(dirp) {
        Ok(_) => {
            let version = resolved
                .iter()
                .find(|p| p.name == real_name)
                .map(|p| p.version.clone())
                .unwrap_or_default();
            println!(
                "added {label}dependency {alias} {req} (resolved {version}){}{}{}",
                if alias != real_name {
                    format!(" (package {real_name})")
                } else {
                    String::new()
                },
                match &written_path {
                    Some(written) => format!(" (path {written})"),
                    None => String::new(),
                },
                match features {
                    Some(features) if !features.is_empty() => {
                        format!(" with features {}", features.join(","))
                    }
                    _ => String::new(),
                }
            );
            if let Some(target) = &target {
                println!("  (declared for target {target})");
            }
            ExitCode::SUCCESS
        }
        Err(e) => {
            eprintln!("yevc: dependency added but lockfile refresh failed: {e}");
            ExitCode::from(e.code)
        }
    }
}

fn collect_tests(dir: &std::path::Path, out: &mut Vec<std::path::PathBuf>) {
    let Ok(rd) = std::fs::read_dir(dir) else {
        return;
    };
    let mut entries: Vec<_> = rd.filter_map(|e| e.ok()).collect();
    entries.sort_by_key(|e| e.file_name());
    for entry in entries {
        let path = entry.path();
        let Ok(file_type) = entry.file_type() else {
            continue;
        };
        if file_type.is_symlink() {
            continue;
        }
        if file_type.is_dir() {
            collect_tests(&path, out);
        } else if path.extension().map(|x| x == "yev").unwrap_or(false) {
            out.push(path);
        }
    }
}

/// Create a fresh private temp directory. `create_dir` fails if the
/// path already exists (including as a planted symlink), so the
/// directory is never shared or followed.
fn fresh_temp_dir(tag: &str) -> Option<std::path::PathBuf> {
    for attempt in 0..100u32 {
        let nanos = std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .map(|d| d.subsec_nanos())
            .unwrap_or(0);
        let dir = std::env::temp_dir().join(format!(
            "yevc-{tag}-{}-{nanos}-{attempt}",
            std::process::id()
        ));
        match std::fs::create_dir(&dir) {
            Ok(()) => return Some(dir),
            Err(e) if e.kind() == std::io::ErrorKind::AlreadyExists => continue,
            Err(_) => return None,
        }
    }
    None
}

thread_local! {
    /// Closure18: true while `yevc test` builds test
    /// binaries. Dev-dependencies resolve only then
    /// (Cargo semantics): a normal build importing a
    /// dev-only package is refused by the graph
    /// check, and dev lock pins are honoured only
    /// here. Closure21: the lockfile pins the full
    /// graph, dev-dependencies marked dev-only.
    static TEST_BUILD: std::cell::Cell<bool> =
        const { std::cell::Cell::new(false) };
    /// Closure21: graph-resolved packages for the
    /// test build in progress (full graph, dev
    /// included), so test imports load exactly the
    /// locked versions. Empty outside `yevc test`.
    static TEST_PREFERRED: std::cell::RefCell<Vec<tools::ResolvedPackage>> =
        const { std::cell::RefCell::new(Vec::new()) };
    /// Closure22: `yevc test` resolved the project
    /// graph (even when the visible subset is empty),
    /// so test imports are restricted to it.
    static TEST_GRAPH_RESOLVED: std::cell::Cell<bool> =
        const { std::cell::Cell::new(false) };
    /// Closure23 stage 9: true while compiling a
    /// build script. Its `pkg:` imports resolve only
    /// against the build-dependency subset of the
    /// graph (cargo semantics): normal/dev/optional
    /// packages are not visible to it, and build
    /// lock pins are honoured only here.
    static BUILD_SCRIPT_BUILD: std::cell::Cell<bool> =
        const { std::cell::Cell::new(false) };
}

fn test_build() -> bool {
    TEST_BUILD.with(|flag| flag.get())
}

fn build_script_build() -> bool {
    BUILD_SCRIPT_BUILD.with(|flag| flag.get())
}

/// One discovered unit test: a zero-argument
/// `fn test_*() -> Bool`, or (closure batch 16) a
/// zero-argument `fn prop_*() -> PropResult` property
/// test, in a `src/` or `tests/` file.
struct UnitTestFile {
    path: std::path::PathBuf,
    /// (name, is_property)
    tests: Vec<(String, bool)>,
}

/// Parse one file (no imports) and list its unit-test
/// and property-test functions: top-level, non-async,
/// zero parameters, `test_* -> Bool` or
/// `prop_* -> PropResult` (the std/proptest result
/// type; the file imports it). A file that does not
/// parse discovers none; the build step reports the
/// real error.
fn discover_unit_tests(path: &std::path::Path) -> Vec<(String, bool)> {
    let Ok(src) = std::fs::read_to_string(path) else {
        return Vec::new();
    };
    let Ok(toks) = lexer::lex(&src) else {
        return Vec::new();
    };
    let Ok(prog) = parser::Parser::new(toks).parse_program() else {
        return Vec::new();
    };
    let mut names = Vec::new();
    for item in &prog.items {
        if let ast::Item::Fn(f) = item {
            if f.is_async || !f.type_params.is_empty() || !f.params.is_empty() {
                continue;
            }
            if f.name.starts_with("test_")
                && f.name.len() > 5
                && matches!(&f.ret, ast::TypeExpr::Named(n, _) if n == "Bool")
            {
                names.push((f.name.clone(), false));
            } else if f.name.starts_with("prop_")
                && f.name.len() > 5
                && matches!(&f.ret, ast::TypeExpr::Named(n, _) if n == "PropResult")
            {
                names.push((f.name.clone(), true));
            }
        }
    }
    names
}

/// Closure21: `test_*`/`prop_*` functions that look like
/// tests but are NOT discovered (async, generic, taking
/// parameters, or wrong return type), with the reason.
/// `--list` prints them so a silently-undiscovered test
/// is visible instead of simply absent.
fn near_miss_tests(path: &std::path::Path) -> Vec<(String, String)> {
    let Ok(src) = std::fs::read_to_string(path) else {
        return Vec::new();
    };
    let Ok(toks) = lexer::lex(&src) else {
        return Vec::new();
    };
    let Ok(prog) = parser::Parser::new(toks).parse_program() else {
        return Vec::new();
    };
    let mut out = Vec::new();
    for item in &prog.items {
        if let ast::Item::Fn(f) = item {
            let want = if f.name.starts_with("test_") && f.name.len() > 5 {
                Some("Bool")
            } else if f.name.starts_with("prop_") && f.name.len() > 5 {
                Some("PropResult")
            } else {
                None
            };
            let Some(want) = want else { continue };
            let reason = if f.is_async {
                Some("async tests are not discovered".to_string())
            } else if !f.type_params.is_empty() {
                Some("generic tests are not discovered".to_string())
            } else if !f.params.is_empty() {
                Some("tests must take no parameters".to_string())
            } else if !matches!(&f.ret, ast::TypeExpr::Named(n, _) if n == want) {
                Some(format!("tests must return {want}"))
            } else {
                None
            };
            if let Some(reason) = reason {
                out.push((f.name.clone(), reason));
            }
        }
    }
    out
}

/// Closure21: LCOV tracefile for `--coverage-lcov`
/// (SF/DA/LF/LH per file; hit counts are 1/0 — coverage
/// records covered lines, not execution counts).
fn lcov_report(
    coverable: &std::collections::HashMap<String, std::collections::HashSet<usize>>,
    covered: &std::collections::HashMap<String, std::collections::HashSet<usize>>,
) -> String {
    let mut paths: Vec<&String> = coverable.keys().collect();
    paths.sort();
    let mut out = String::new();
    for path in paths {
        let lines = &coverable[path];
        let hit = covered.get(path).cloned().unwrap_or_default();
        let mut sorted: Vec<usize> = lines.iter().cloned().collect();
        sorted.sort_unstable();
        out.push_str(&format!("SF:{path}\n"));
        for line in &sorted {
            out.push_str(&format!(
                "DA:{line},{}\n",
                if hit.contains(line) { 1 } else { 0 }
            ));
        }
        out.push_str(&format!(
            "LF:{}\nLH:{}\nend_of_record\n",
            sorted.len(),
            sorted.iter().filter(|l| hit.contains(l)).count()
        ));
    }
    out
}

/// Build `entry` (a source file on disk) to `output`, optionally
/// with line-coverage instrumentation of the root file's free
/// functions. Returns the coverable (file_idx, line) set and the
/// root file's display path when coverage is on.
fn build_test_binary(
    entry: &std::path::Path,
    output: &std::path::Path,
    coverage: bool,
    coverage_imports: bool,
    exclude_fn_after_line: Option<usize>,
) -> Result<Option<(std::collections::HashSet<(usize, usize)>, Vec<String>)>, ExitCode> {
    let path = entry.to_string_lossy().to_string();
    let src = read_source(&path)?;
    let mut front = frontend(&path, &src).map_err(|errors| {
        print_errors(&errors);
        ExitCode::from(1)
    })?;
    if !coverage {
        let module = yir::lower(&front.prog, &mut front.checker);
        if let Err(e) = module.verify() {
            eprintln!("yevc: internal error: invalid YIR: {e}");
            return Err(ExitCode::from(2));
        }
        let code = build(&module, &output.to_string_lossy(), false, true);
        return if code == ExitCode::SUCCESS {
            Ok(None)
        } else {
            Err(code)
        };
    }
    let instrumented = debugger::instrument(
        &front.prog,
        debugger::Mode::Coverage,
        !coverage_imports,
        LINE_OFFSET,
        None,
    );
    let coverable: std::collections::HashSet<(usize, usize)> = instrumented
        .lines
        .iter()
        .filter(|(file_idx, fname, line)| {
            // With --coverage-imports, imported project
            // files count; standard-library units (a
            // `/std/` path segment) do not, unless the
            // root file itself is one.
            let std_import = *file_idx != 0
                && front
                    .files
                    .get(*file_idx)
                    .is_some_and(|path| path.contains("/std/"));
            !std_import
                && !(fname == "main"
                    && exclude_fn_after_line
                        .map(|limit| *line > limit)
                        .unwrap_or(false))
        })
        .map(|(file_idx, _, line)| (*file_idx, *line))
        .collect();
    let mut checker = checker::Checker::new();
    let errors = checker.check_program(&instrumented.prog);
    if !errors.is_empty() {
        eprintln!("yevc: coverage instrumentation does not check for {path}:");
        for mut diag in errors {
            let (file, line) = front.file_for_line(diag.span.line);
            diag.span.line = line.max(1);
            eprintln!("{}", diag.render(&file));
        }
        return Err(ExitCode::from(1));
    }
    let module = yir::lower(&instrumented.prog, &mut checker);
    if let Err(e) = module.verify() {
        eprintln!("yevc: internal error: invalid YIR: {e}");
        return Err(ExitCode::from(2));
    }
    let code = build(&module, &output.to_string_lossy(), false, true);
    if code != ExitCode::SUCCESS {
        return Err(code);
    }
    Ok(Some((coverable, front.files.clone())))
}

/// Run a test binary with a timeout, stdout/stderr to files.
/// Returns (exit success, timed out).
fn run_test_binary(
    bin: &std::path::Path,
    args: &[String],
    stdout_path: &std::path::Path,
    stderr_path: &std::path::Path,
    timeout_ms: u64,
) -> Result<(bool, bool), String> {
    let stdout_file = std::fs::File::create(stdout_path).map_err(|e| e.to_string())?;
    let stderr_file = std::fs::File::create(stderr_path).map_err(|e| e.to_string())?;
    let mut command = std::process::Command::new(bin);
    command
        .args(args)
        .stdin(std::process::Stdio::null())
        .stdout(stdout_file)
        .stderr(stderr_file);
    #[cfg(unix)]
    {
        use std::os::unix::process::CommandExt;
        command.process_group(0);
    }
    let mut child = command.spawn()
        .map_err(|e| e.to_string())?;
    let deadline = std::time::Instant::now() + std::time::Duration::from_millis(timeout_ms);
    loop {
        match child.try_wait() {
            Ok(Some(status)) => return Ok((status.success(), false)),
            Ok(None) => {
                if std::time::Instant::now() >= deadline {
                    build_sandbox_linux::kill_process_group(child.id());
                    let _ = child.kill();
                    let _ = child.wait();
                    return Ok((false, true));
                }
                std::thread::sleep(std::time::Duration::from_millis(5));
            }
            Err(e) => return Err(e.to_string()),
        }
    }
}

/// Split coverage markers out of captured stdout: returns the
/// program's own output and the covered (file_idx, line) set.
fn split_coverage(stdout: &str) -> (String, std::collections::HashSet<(usize, usize)>) {
    let mut kept = String::new();
    let mut covered = std::collections::HashSet::new();
    for line in stdout.split_inclusive('\n') {
        let trimmed = line.trim_end_matches(['\n', '\r']);
        if let Some(rest) = trimmed.strip_prefix(debugger::COV_MARKER) {
            let parts: Vec<&str> = rest.split('\t').collect();
            // "\tline\t<fn>\t<line>\t<file_idx>\ttid=<id>"
            if parts.len() >= 5 {
                if let (Ok(l), Ok(f)) = (parts[3].parse::<usize>(), parts[4].parse::<usize>()) {
                    covered.insert((f, l));
                }
            }
            continue;
        }
        kept.push_str(line);
    }
    (kept, covered)
}

/// Rename a top-level `fn main` in `src` so a generated harness
/// `main` can be appended (unit-test files may also be programs).
/// Token-precise: only a `fn` at brace depth 0 followed by the
/// identifier `main`.
fn rename_top_level_main(src: &str) -> String {
    let Ok(toks) = lexer::lex(src) else {
        return src.to_string();
    };
    let mut depth: i64 = 0;
    for (i, tok) in toks.iter().enumerate() {
        match &tok.tok {
            lexer::Tok::LBrace => depth += 1,
            lexer::Tok::RBrace => depth -= 1,
            lexer::Tok::Fn if depth == 0 => {
                if let Some(next) = toks.get(i + 1) {
                    if matches!(&next.tok, lexer::Tok::Ident(n) if n == "main") {
                        // Byte offset of (line, col): col is 1-based chars.
                        let mut offset = 0usize;
                        for (ln, line) in src.split_inclusive('\n').enumerate() {
                            if ln + 1 == next.span.line {
                                let col_bytes: usize = line
                                    .chars()
                                    .take(next.span.col - 1)
                                    .map(|c| c.len_utf8())
                                    .sum();
                                offset += col_bytes;
                                break;
                            }
                            offset += line.len();
                        }
                        if src[offset..].starts_with("main") {
                            let mut out = src.to_string();
                            out.replace_range(offset..offset + 4, "__yevc_test_main");
                            return out;
                        }
                    }
                }
            }
            _ => {}
        }
    }
    src.to_string()
}

/// `yevc test <project-dir> [--coverage]
/// [--coverage-imports] [--coverage-json]
/// [--filter <substr>] [--list]` (closure10 stage 7,
/// closure11 coverage extensions).
///
/// Two kinds of tests, discovered automatically:
/// - program tests: `tests/**/*.yev` with a sibling `.expected`
///   file; the program's stdout must match it exactly
///   (historical behavior, unchanged).
/// - unit tests: zero-argument `fn test_*() -> Bool`
///   and property tests `fn prop_*() -> PropResult`
///   (closure batch 16; the file imports
///   std/proptest, the report with seed/counterexample
///   is printed, gave-up counts as failure) in
///   `src/**/*.yev`, `lib/**/*.yev`, or a
///   `tests/**/*.yev` file without a
///   `.expected`. Each runs in its own process (the file is
///   built once with a generated harness `main`; a file's own
///   `main` is renamed out of the way). Returning `false`, or
///   panicking, fails that one test.
///
/// `--list` prints every discovered test and runs nothing.
/// `--filter <substr>` runs only tests whose `path` or
/// `path::test_name` contains the substring. `--coverage`
/// instruments the root file of each test binary (free
/// functions and methods, statement lines including match
/// arms and closures) and reports covered/coverable lines
/// per file plus the uncovered line numbers.
/// `--coverage-imports` also counts imported project files
/// (standard-library units excluded); `--coverage-json`
/// additionally prints the report as one JSON object.
/// `--junit <path>` (closure20) additionally writes a
/// JUnit XML report (one testcase per test run, failure
/// message and elapsed time included) for CI systems;
/// it cannot be combined with `--list`, and a report
/// that cannot be written is an error (exit 2), never
/// silently dropped. Closure21: build/read/harness/
/// spawn/timeout cases are JUnit `<error>`s, assertion
/// and stdout mismatches `<failure>`s; `--exact` makes
/// `--filter` match a whole label or test name;
/// `--timeout-ms <ms>` overrides `YEV_TEST_TIMEOUT_MS`;
/// `--coverage-lcov <path>` also writes an LCOV
/// tracefile; `--list` also prints near-miss
/// `test_*`/`prop_*` functions that are not discovered
/// (with the reason) and unit tests shadowed by a
/// sibling `.expected`, neither counted. Coverage
/// counts generic/async/reference-returning bodies and
/// tail-expression lines (closure16).
/// One finished test for the JUnit report (closure20):
/// classname is the test file, name the test function
/// (or file name for a program test), failure the
/// failure message when it did not pass.
struct JunitCase {
    classname: String,
    name: String,
    failure: Option<String>,
    /// Closure21: true when the test could not run as
    /// intended (build/read/harness/spawn/timeout) —
    /// JUnit `<error>`, distinct from an assertion
    /// `<failure>`.
    error: bool,
    seconds: f64,
}

fn xml_escape(text: &str) -> String {
    let mut out = String::new();
    for c in text.chars() {
        match c {
            '&' => out.push_str("&amp;"),
            '<' => out.push_str("&lt;"),
            '>' => out.push_str("&gt;"),
            '"' => out.push_str("&quot;"),
            '\'' => out.push_str("&apos;"),
            // XML 1.0 cannot carry most control
            // characters even escaped; drop them rather
            // than emit a report parsers reject.
            c if (c as u32) < 0x20 && c != '\t' && c != '\n' && c != '\r' => {}
            c => out.push(c),
        }
    }
    out
}

fn junit_xml(cases: &[JunitCase]) -> String {
    let failures = cases
        .iter()
        .filter(|c| c.failure.is_some() && !c.error)
        .count();
    let errors = cases
        .iter()
        .filter(|c| c.failure.is_some() && c.error)
        .count();
    let total: f64 = cases.iter().map(|c| c.seconds).sum();
    let mut out = String::from("<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n");
    out.push_str(&format!(
        "<testsuites tests=\"{}\" failures=\"{}\" errors=\"{}\" time=\"{:.3}\">\n",
        cases.len(),
        failures,
        errors,
        total
    ));
    out.push_str(&format!(
        "  <testsuite name=\"yevc test\" tests=\"{}\" failures=\"{}\" errors=\"{}\" skipped=\"0\" time=\"{:.3}\">\n",
        cases.len(),
        failures,
        errors,
        total
    ));
    for case in cases {
        out.push_str(&format!(
            "    <testcase classname=\"{}\" name=\"{}\" time=\"{:.3}\">",
            xml_escape(&case.classname),
            xml_escape(&case.name),
            case.seconds
        ));
        match &case.failure {
            None => out.push_str("</testcase>\n"),
            Some(message) => {
                let tag = if case.error { "error" } else { "failure" };
                out.push_str(&format!(
                    "\n      <{tag} message=\"{}\">{}</{tag}>\n    </testcase>\n",
                    xml_escape(message),
                    xml_escape(message)
                ));
            }
        }
    }
    out.push_str("  </testsuite>\n</testsuites>\n");
    out
}

fn cmd_test(args: &[String]) -> ExitCode {
    TEST_BUILD.with(|flag| flag.set(true));
    let mut dir: Option<&str> = None;
    let mut coverage = false;
    let mut coverage_imports = false;
    let mut coverage_json = false;
    let mut list_only = false;
    let mut filter: Option<String> = None;
    let mut exact = false;
    let mut timeout_flag: Option<u64> = None;
    let mut lcov_path: Option<String> = None;
    let mut junit_path: Option<String> = None;
    // Closure21 stage 9: `test --locked/--offline/
    // --frozen/--features/--no-default-features`,
    // like build; `--features dep/feature` requests
    // a feature on a (dev-)dependency from the CLI.
    let mut locked = false;
    let mut offline = false;
    // Closure24: tracked so `--list` can refuse it
    // like the other run-only flags instead of
    // silently approving build scripts nothing runs.
    let mut allow_build_scripts = false;
    let mut features: Vec<String> = Vec::new();
    let mut allow_default = true;
    let mut i = 0;
    while i < args.len() {
        match args[i].as_str() {
            "--coverage" => coverage = true,
            "--coverage-imports" => {
                coverage = true;
                coverage_imports = true;
            }
            "--coverage-json" => {
                coverage = true;
                coverage_json = true;
            }
            "--list" => list_only = true,
            "--locked" => locked = true,
            "--offline" => offline = true,
            "--frozen" => {
                locked = true;
                offline = true;
            }
            "--no-default-features" => allow_default = false,
            "--allow-build-scripts" => {
                allow_build_scripts = true;
                std::env::set_var("YEV_ALLOW_BUILD_SCRIPTS", "1")
            }
            "--features" => match parse_features_flag(args, i, "test", &mut features) {
                Ok(next) => i = next - 1,
                Err(code) => return code,
            },
            flag if flag.starts_with("--features=") => {
                match parse_features_flag(args, i, "test", &mut features) {
                    Ok(next) => i = next - 1,
                    Err(code) => return code,
                }
            }
            "--exact" => exact = true,
            // Closure22: value flags accept `--flag=value`
            // (parity with `--features=`), refuse duplicates
            // instead of silently last-wins, and refuse an
            // empty `--filter` (substring would match
            // everything, `--exact` nothing, neither said so).
            flag if flag == "--timeout-ms" || flag.starts_with("--timeout-ms=") => {
                if timeout_flag.is_some() {
                    return usage_error("`test --timeout-ms` given twice");
                }
                let value = match flag.strip_prefix("--timeout-ms=") {
                    Some(v) => v.to_string(),
                    None => {
                        i += 1;
                        let Some(value) = args.get(i) else {
                            return usage_error("`test --timeout-ms` takes a millisecond argument");
                        };
                        value.clone()
                    }
                };
                match value.parse::<u64>() {
                    Ok(v) if v > 0 => timeout_flag = Some(v),
                    _ => return usage_error("`test --timeout-ms` must be a positive integer"),
                }
            }
            flag if flag == "--coverage-lcov" || flag.starts_with("--coverage-lcov=") => {
                if lcov_path.is_some() {
                    return usage_error("`test --coverage-lcov` given twice");
                }
                let value = match flag.strip_prefix("--coverage-lcov=") {
                    Some(v) if !v.is_empty() => v.to_string(),
                    Some(_) => {
                        return usage_error("`test --coverage-lcov` takes a report path argument")
                    }
                    None => {
                        i += 1;
                        let Some(value) = args.get(i) else {
                            return usage_error(
                                "`test --coverage-lcov` takes a report path argument",
                            );
                        };
                        value.clone()
                    }
                };
                coverage = true;
                lcov_path = Some(value);
            }
            flag if flag == "--junit" || flag.starts_with("--junit=") => {
                if junit_path.is_some() {
                    return usage_error("`test --junit` given twice");
                }
                let value = match flag.strip_prefix("--junit=") {
                    Some(v) if !v.is_empty() => v.to_string(),
                    Some(_) => return usage_error("`test --junit` takes a report path argument"),
                    None => {
                        i += 1;
                        let Some(value) = args.get(i) else {
                            return usage_error("`test --junit` takes a report path argument");
                        };
                        value.clone()
                    }
                };
                junit_path = Some(value);
            }
            flag if flag == "--filter" || flag.starts_with("--filter=") => {
                if filter.is_some() {
                    return usage_error("`test --filter` given twice");
                }
                let value = match flag.strip_prefix("--filter=") {
                    Some(v) => v.to_string(),
                    None => {
                        i += 1;
                        let Some(value) = args.get(i) else {
                            return usage_error("`test --filter` takes a substring argument");
                        };
                        value.clone()
                    }
                };
                if value.is_empty() {
                    return usage_error("`test --filter` must not be empty");
                }
                filter = Some(value);
            }
            flag if flag.starts_with('-') => {
                return usage_error(&format!("unknown flag `{flag}` for `test`"));
            }
            positional => {
                if dir.is_some() {
                    return usage_error("`test` takes exactly one project directory");
                }
                dir = Some(positional);
            }
        }
        i += 1;
    }
    let Some(dir) = dir else {
        return usage_error("`test` takes exactly one project directory");
    };
    if list_only && junit_path.is_some() {
        return usage_error("`test --junit` cannot be combined with `--list` (nothing runs)");
    }
    if list_only && (locked || !features.is_empty()) {
        return usage_error(
            "`test --locked/--features` cannot be combined with `--list` (nothing runs)",
        );
    }
    if offline {
        std::env::set_var("YEV_OFFLINE", "1");
    }
    if list_only && coverage {
        return usage_error("`test --coverage*` cannot be combined with `--list` (nothing runs)");
    }
    // Closure22: the remaining run-only flags refuse
    // `--list` too, and the two report paths must differ
    // (same path silently overwrote one report).
    if list_only && (timeout_flag.is_some() || offline || !allow_default) {
        return usage_error(
            "`test --timeout-ms/--offline/--no-default-features` cannot be combined \
             with `--list` (nothing runs)",
        );
    }
    if list_only && allow_build_scripts {
        return usage_error(
            "`test --allow-build-scripts` cannot be combined with `--list` \
             (nothing runs, so no build script would run either)",
        );
    }
    if junit_path.is_some() && junit_path == lcov_path {
        return usage_error("`test --junit` and `--coverage-lcov` must be different paths");
    }
    if exact && filter.is_none() {
        return usage_error("`test --exact` requires `--filter <name>`");
    }
    let dirp = std::path::Path::new(dir);
    if !dirp.is_dir() {
        eprintln!("yevc: cannot read project directory {}", dirp.display());
        return ExitCode::from(2);
    }
    let mut test_files = Vec::new();
    collect_tests(&dirp.join("tests"), &mut test_files);
    test_files.sort();
    let mut src_files = Vec::new();
    collect_tests(&dirp.join("src"), &mut src_files);
    collect_tests(&dirp.join("lib"), &mut src_files);
    src_files.sort();

    // Classify: program tests (tests/ + .expected), unit-test
    // files (test_* fns in src/, or tests/ without .expected),
    // and tests/ files with neither (historical FAIL).
    let mut program_tests: Vec<std::path::PathBuf> = Vec::new();
    let mut missing_expected: Vec<std::path::PathBuf> = Vec::new();
    let mut unit_files: Vec<UnitTestFile> = Vec::new();
    for path in &test_files {
        if path.with_extension("expected").is_file() {
            program_tests.push(path.clone());
        } else {
            let tests = discover_unit_tests(path);
            if tests.is_empty() {
                missing_expected.push(path.clone());
            } else {
                unit_files.push(UnitTestFile {
                    path: path.clone(),
                    tests,
                });
            }
        }
    }
    for path in &src_files {
        let tests = discover_unit_tests(path);
        if !tests.is_empty() {
            unit_files.push(UnitTestFile {
                path: path.clone(),
                tests,
            });
        }
    }
    let matches_filter = |label: &str| match &filter {
        None => true,
        Some(f) if exact => {
            label == f
                || label.rsplit("::").next() == Some(f.as_str())
                || label.rsplit('/').next() == Some(f.as_str())
        }
        Some(f) => label.contains(f.as_str()),
    };
    if list_only {
        let mut count = 0usize;
        for path in &program_tests {
            let label = path.display().to_string();
            if matches_filter(&label) {
                println!("{label}");
                count += 1;
            }
        }
        for unit in &unit_files {
            for (name, _) in &unit.tests {
                let label = format!("{}::{name}", unit.path.display());
                if matches_filter(&label) {
                    println!("{label}");
                    count += 1;
                }
            }
        }
        for path in &missing_expected {
            let label = path.display().to_string();
            if matches_filter(&label) {
                println!("{label} (missing .expected, no test_* functions)");
                count += 1;
            }
        }
        // Closure21: visible, not counted — near-miss
        // test functions and unit tests shadowed by a
        // sibling .expected (program test wins).
        for path in src_files.iter().chain(test_files.iter()) {
            for (name, reason) in near_miss_tests(path) {
                let label = format!("{}::{name}", path.display());
                if matches_filter(&label) {
                    println!("{label} (not discovered: {reason})");
                }
            }
        }
        for path in &program_tests {
            for (name, _) in discover_unit_tests(path) {
                let label = format!("{}::{name}", path.display());
                if matches_filter(&label) {
                    println!("{label} (not run: file is a program test with .expected)");
                }
            }
        }
        println!("{count} tests discovered");
        return ExitCode::SUCCESS;
    }
    let total_planned = program_tests
        .iter()
        .filter(|p| matches_filter(&p.display().to_string()))
        .count()
        + unit_files
            .iter()
            .flat_map(|u| {
                u.tests
                    .iter()
                    .map(move |(n, _)| format!("{}::{n}", u.path.display()))
            })
            .filter(|label| matches_filter(label))
            .count()
        + missing_expected
            .iter()
            .filter(|p| matches_filter(&p.display().to_string()))
            .count();
    if total_planned == 0 {
        eprintln!(
            "yevc: no tests found under {} (tests/**/*.yev with .expected, or fn test_*() -> Bool in src/, lib/ or tests/)",
            dirp.display()
        );
        println!("0/0 tests passed");
        if let Some(path) = &junit_path {
            if let Err(e) = std::fs::write(path, junit_xml(&[])) {
                eprintln!("yevc: cannot write JUnit report {path}: {e}");
                return ExitCode::from(2);
            }
        }
        if let Some(path) = &lcov_path {
            if let Err(e) = std::fs::write(path, "") {
                eprintln!("yevc: cannot write LCOV report {path}: {e}");
                return ExitCode::from(2);
            }
        }
        return ExitCode::from(1);
    }
    // Closure21/22 stage 9: resolve the pinned graph
    // before building any test, honour/refresh
    // yev.lock exactly like a build (canonical pinned
    // graph), and load test imports at the resolved
    // normal+dev versions — build and unenabled
    // optional packages stay invisible to tests too.
    // A directory without yev.toml keeps the
    // historical behaviour (no graph, no lock) unless
    // --locked/--features asked for one.
    if dirp.join("yev.toml").is_file() {
        match tools::resolve_project_graph_scoped(
            dirp,
            &features,
            allow_default,
            tools::GraphOptions::pinned(),
        ) {
            Ok((ctx, graph)) => {
                let resolved = graph.subset(tools::SCOPE_NORMAL | tools::SCOPE_DEV);
                let pinned = match tools::resolve_project_graph_pinned(dirp) {
                    Ok((_, pinned)) => pinned,
                    Err(e) => {
                        eprintln!("yevc: {e}");
                        return ExitCode::from(1);
                    }
                };
                if locked {
                    match &ctx.lock {
                        None => {
                            eprintln!(
                                "yevc: --locked but there is no yev.lock in {}; run `yevc lock {dir}` first",
                                ctx.lock_dir.display()
                            );
                            return ExitCode::from(1);
                        }
                        Some(lock) => {
                            if let Some(reason) = tools::lock_staleness_scoped(&ctx, lock, &pinned)
                            {
                                eprintln!(
                                    "yevc: --locked but yev.lock is stale: {reason}; run `yevc lock {dir}` to refresh it"
                                );
                                return ExitCode::from(1);
                            }
                        }
                    }
                } else {
                    let lock_text =
                        match &ctx.workspace {
                            Some(ws) => Some(tools::workspace_lockfile_text_scoped(ws, &pinned)),
                            None => std::fs::read(dirp.join(&ctx.manifest.entry)).ok().map(
                                |entry_src| {
                                    tools::lockfile_text_scoped(&ctx.manifest, &entry_src, &pinned)
                                },
                            ),
                        };
                    if let Some(lock_text) = lock_text {
                        let lock_path = ctx.lock_dir.join("yev.lock");
                        if let Err(e) = std::fs::write(&lock_path, lock_text) {
                            eprintln!("yevc: cannot write {}: {e}", lock_path.display());
                            return ExitCode::from(2);
                        }
                    }
                }
                // Closure23: build scripts run before
                // tests compile (explicit approval, as
                // in `yevc build`).
                let targets = vec![(dirp.to_path_buf(), ctx.manifest.clone())];
                let code = run_build_scripts(&targets, &graph, &features);
                if code != ExitCode::SUCCESS {
                    return code;
                }
                TEST_PREFERRED.with(|cell| *cell.borrow_mut() = resolved);
                TEST_GRAPH_RESOLVED.with(|flag| flag.set(true));
            }
            Err(e) => {
                eprintln!("yevc: {e}");
                return ExitCode::from(1);
            }
        }
    } else if locked || !features.is_empty() {
        eprintln!(
            "yevc: `test --locked/--features` needs a project directory with yev.toml ({dir} has none)"
        );
        return ExitCode::from(2);
    }
    let timeout_ms: u64 = timeout_flag.unwrap_or_else(|| {
        std::env::var("YEV_TEST_TIMEOUT_MS")
            .ok()
            .and_then(|v| v.parse().ok())
            .filter(|v| *v > 0)
            .unwrap_or(10_000)
    });
    let Some(tmp_dir) = fresh_temp_dir("test") else {
        eprintln!("yevc: cannot create a unique temporary directory");
        return ExitCode::from(2);
    };
    let mut passed = 0usize;
    let mut ran = 0usize;
    let mut junit_cases: Vec<JunitCase> = Vec::new();
    // Coverage aggregates per display path.
    let mut cov_coverable: std::collections::HashMap<String, std::collections::HashSet<usize>> =
        std::collections::HashMap::new();
    let mut cov_covered: std::collections::HashMap<String, std::collections::HashSet<usize>> =
        std::collections::HashMap::new();
    let mut record_coverage =
        |info: &Option<(std::collections::HashSet<(usize, usize)>, Vec<String>)>,
         covered: &std::collections::HashSet<(usize, usize)>| {
            if let Some((coverable, files)) = info {
                for (file_idx, line) in coverable {
                    if let Some(path) = files.get(*file_idx) {
                        cov_coverable.entry(path.clone()).or_default().insert(*line);
                    }
                }
                for (file_idx, line) in covered {
                    if coverable.contains(&(*file_idx, *line)) {
                        if let Some(path) = files.get(*file_idx) {
                            cov_covered.entry(path.clone()).or_default().insert(*line);
                        }
                    }
                }
            }
        };

    // Program tests.
    for (idx, test) in program_tests.iter().enumerate() {
        if !matches_filter(&test.display().to_string()) {
            continue;
        }
        ran += 1;
        let started = std::time::Instant::now();
        let case_name = test
            .file_name()
            .map(|n| n.to_string_lossy().into_owned())
            .unwrap_or_else(|| test.display().to_string());
        let bin = tmp_dir.join(format!("test-{idx}"));
        let cov_info = match build_test_binary(test, &bin, coverage, coverage_imports, None) {
            Ok(info) => info,
            Err(_) => {
                println!("FAIL {} (build)", test.display());
                junit_cases.push(JunitCase {
                    classname: test.display().to_string(),
                    name: case_name,
                    failure: Some("build failed".to_string()),
                    error: true,
                    seconds: started.elapsed().as_secs_f64(),
                });
                continue;
            }
        };
        let expected_path = test.with_extension("expected");
        let expected = std::fs::read_to_string(&expected_path).unwrap_or_default();
        let stdout_path = tmp_dir.join(format!("test-{idx}.out"));
        let stderr_path = tmp_dir.join(format!("test-{idx}.err"));
        match run_test_binary(&bin, &[], &stdout_path, &stderr_path, timeout_ms) {
            Ok((_, true)) => {
                println!("FAIL {} (timeout after {timeout_ms} ms)", test.display());
                junit_cases.push(JunitCase {
                    classname: test.display().to_string(),
                    name: case_name.clone(),
                    failure: Some(format!("timeout after {timeout_ms} ms")),
                    error: true,
                    seconds: started.elapsed().as_secs_f64(),
                });
            }
            Ok((success, false)) => {
                let raw = std::fs::read_to_string(&stdout_path).unwrap_or_default();
                let (stdout, covered) = split_coverage(&raw);
                record_coverage(&cov_info, &covered);
                if success && stdout == expected {
                    passed += 1;
                    println!("PASS {}", test.display());
                    junit_cases.push(JunitCase {
                        classname: test.display().to_string(),
                        name: case_name.clone(),
                        failure: None,
                        error: false,
                        seconds: started.elapsed().as_secs_f64(),
                    });
                } else {
                    let stderr = std::fs::read_to_string(&stderr_path).unwrap_or_default();
                    println!(
                        "FAIL {} (exit ok: {success}, stdout {stdout:?}, expected {expected:?}{})",
                        test.display(),
                        if stderr.is_empty() {
                            String::new()
                        } else {
                            format!(", stderr {stderr:?}")
                        }
                    );
                    junit_cases.push(JunitCase {
                        classname: test.display().to_string(),
                        name: case_name.clone(),
                        failure: Some(format!(
                            "exit ok: {success}, stdout {stdout:?}, expected {expected:?}{}",
                            if stderr.is_empty() {
                                String::new()
                            } else {
                                format!(", stderr {stderr:?}")
                            }
                        )),
                        error: false,
                        seconds: started.elapsed().as_secs_f64(),
                    });
                }
            }
            Err(e) => {
                println!("FAIL {} ({e})", test.display());
                junit_cases.push(JunitCase {
                    classname: test.display().to_string(),
                    name: case_name.clone(),
                    failure: Some(e.to_string()),
                    error: true,
                    seconds: started.elapsed().as_secs_f64(),
                });
            }
        }
    }
    for path in &missing_expected {
        if !matches_filter(&path.display().to_string()) {
            continue;
        }
        ran += 1;
        println!(
            "FAIL {} (missing .expected file: {}, and no test_* functions discovered)",
            path.display(),
            path.with_extension("expected").display()
        );
        junit_cases.push(JunitCase {
            classname: path.display().to_string(),
            name: path
                .file_name()
                .map(|n| n.to_string_lossy().into_owned())
                .unwrap_or_else(|| path.display().to_string()),
            failure: Some(format!(
                "missing .expected file: {}, and no test_* functions discovered",
                path.with_extension("expected").display()
            )),
            error: false,
            seconds: 0.0,
        });
    }

    // Unit tests: one harness binary per file, one process per
    // test function.
    for (idx, unit) in unit_files.iter().enumerate() {
        let selected: Vec<&(String, bool)> = unit
            .tests
            .iter()
            .filter(|(name, _)| matches_filter(&format!("{}::{name}", unit.path.display())))
            .collect();
        if selected.is_empty() {
            continue;
        }
        let src = match std::fs::read_to_string(&unit.path) {
            Ok(s) => s,
            Err(e) => {
                for (name, _) in &selected {
                    ran += 1;
                    println!("FAIL {}::{name} (read: {e})", unit.path.display());
                    junit_cases.push(JunitCase {
                        classname: unit.path.display().to_string(),
                        name: name.clone(),
                        failure: Some(format!("read: {e}")),
                        error: true,
                        seconds: 0.0,
                    });
                }
                continue;
            }
        };
        let orig_lines = src.lines().count();
        let mut harness = rename_top_level_main(&src);
        if !harness.ends_with('\n') {
            harness.push('\n');
        }
        harness.push_str(
            "\nfn main() -> Int {\n    let only = if arg_count() > 1 { arg(1) } else { \"\" };\n    var failures: Int = 0;\n    var ran: Int = 0;\n",
        );
        for (name, is_property) in &unit.tests {
            if *is_property {
                // Property test: run it, print the
                // proptest report (seed, counterexample
                // and replay on failure), pass iff the
                // property passed (gave-up is a failure
                // here, as prop_assert records it).
                harness.push_str(&format!(
                    "    if &only == &\"\" || &only == &\"{name}\" {{\n        ran = ran + 1;\n        let prop_result = {name}();\n        println(prop_result_report(&prop_result));\n        if prop_result.passed {{\n            println(\"ok {name}\");\n        }} else {{\n            println(\"not ok {name}\");\n            failures = failures + 1;\n        }}\n    }}\n"
                ));
            } else {
                harness.push_str(&format!(
                    "    if &only == &\"\" || &only == &\"{name}\" {{\n        ran = ran + 1;\n        if {name}() {{\n            println(\"ok {name}\");\n        }} else {{\n            println(\"not ok {name}\");\n            failures = failures + 1;\n        }}\n    }}\n"
                ));
            }
        }
        harness.push_str(
            "    if ran == 0 {\n        println(\"no such test\");\n        return 2;\n    }\n    if failures > 0 {\n        return 1;\n    }\n    return 0;\n}\n",
        );
        // The harness lives beside the source file so its
        // relative imports resolve exactly as the file's do.
        let harness_path = unit
            .path
            .with_file_name(format!(".yevc-test-{}-{idx}.yev", std::process::id()));
        if let Err(e) = std::fs::write(&harness_path, &harness) {
            for (name, _) in &selected {
                ran += 1;
                println!("FAIL {}::{name} (harness write: {e})", unit.path.display());
                junit_cases.push(JunitCase {
                    classname: unit.path.display().to_string(),
                    name: name.clone(),
                    failure: Some(format!("harness write: {e}")),
                    error: true,
                    seconds: 0.0,
                });
            }
            continue;
        }
        let bin = tmp_dir.join(format!("unit-{idx}"));
        let cov_info = build_test_binary(
            &harness_path,
            &bin,
            coverage,
            coverage_imports,
            Some(orig_lines),
        );
        let _ = std::fs::remove_file(&harness_path);
        let cov_info = match cov_info {
            Ok(info) => {
                // Coverage lines belong to the source file, not
                // the generated harness beside it.
                info.map(|(coverable, mut files)| {
                    if let Some(root) = files.first_mut() {
                        *root = unit.path.display().to_string();
                    }
                    (coverable, files)
                })
            }
            Err(_) => {
                for (name, _) in &selected {
                    ran += 1;
                    println!("FAIL {}::{name} (build)", unit.path.display());
                    junit_cases.push(JunitCase {
                        classname: unit.path.display().to_string(),
                        name: name.clone(),
                        failure: Some("build failed".to_string()),
                        error: true,
                        seconds: 0.0,
                    });
                }
                continue;
            }
        };
        for (tidx, (name, is_property)) in selected.iter().enumerate() {
            ran += 1;
            let started = std::time::Instant::now();
            let stdout_path = tmp_dir.join(format!("unit-{idx}-{tidx}.out"));
            let stderr_path = tmp_dir.join(format!("unit-{idx}-{tidx}.err"));
            match run_test_binary(
                &bin,
                std::slice::from_ref(name),
                &stdout_path,
                &stderr_path,
                timeout_ms,
            ) {
                Ok((_, true)) => {
                    println!(
                        "FAIL {}::{name} (timeout after {timeout_ms} ms)",
                        unit.path.display()
                    );
                    junit_cases.push(JunitCase {
                        classname: unit.path.display().to_string(),
                        name: name.clone(),
                        failure: Some(format!("timeout after {timeout_ms} ms")),
                        error: true,
                        seconds: started.elapsed().as_secs_f64(),
                    });
                }
                Ok((success, false)) => {
                    let raw = std::fs::read_to_string(&stdout_path).unwrap_or_default();
                    let (stdout, covered) = split_coverage(&raw);
                    record_coverage(&cov_info, &covered);
                    if success && stdout.contains(&format!("ok {name}")) {
                        passed += 1;
                        println!("PASS {}::{name}", unit.path.display());
                        junit_cases.push(JunitCase {
                            classname: unit.path.display().to_string(),
                            name: name.clone(),
                            failure: None,
                            error: false,
                            seconds: started.elapsed().as_secs_f64(),
                        });
                        if *is_property {
                            // Surface the property report
                            // (cases/seed) on success too,
                            // not only on failure.
                            for line in stdout.lines() {
                                if line.starts_with("property ") {
                                    println!("  {line}");
                                }
                            }
                        }
                    } else {
                        let stderr = std::fs::read_to_string(&stderr_path).unwrap_or_default();
                        println!(
                            "FAIL {}::{name} (exit ok: {success}, stdout {stdout:?}{})",
                            unit.path.display(),
                            if stderr.is_empty() {
                                String::new()
                            } else {
                                format!(", stderr {stderr:?}")
                            }
                        );
                        junit_cases.push(JunitCase {
                            classname: unit.path.display().to_string(),
                            name: name.clone(),
                            failure: Some(format!(
                                "exit ok: {success}, stdout {stdout:?}{}",
                                if stderr.is_empty() {
                                    String::new()
                                } else {
                                    format!(", stderr {stderr:?}")
                                }
                            )),
                            error: false,
                            seconds: started.elapsed().as_secs_f64(),
                        });
                    }
                }
                Err(e) => {
                    println!("FAIL {}::{name} ({e})", unit.path.display());
                    junit_cases.push(JunitCase {
                        classname: unit.path.display().to_string(),
                        name: name.clone(),
                        failure: Some(e.to_string()),
                        error: true,
                        seconds: started.elapsed().as_secs_f64(),
                    });
                }
            }
        }
    }
    let _ = std::fs::remove_dir_all(&tmp_dir);
    println!("{passed}/{ran} tests passed");
    if coverage {
        let mut paths: Vec<&String> = cov_coverable.keys().collect();
        paths.sort();
        let mut total_coverable = 0usize;
        let mut total_covered = 0usize;
        for path in &paths {
            let coverable = &cov_coverable[*path];
            let covered = cov_covered.get(*path).cloned().unwrap_or_default();
            let hit = coverable.intersection(&covered).count();
            total_coverable += coverable.len();
            total_covered += hit;
            let pct = if coverable.is_empty() {
                100.0
            } else {
                hit as f64 * 100.0 / coverable.len() as f64
            };
            let mut uncovered: Vec<usize> = coverable.difference(&covered).cloned().collect();
            uncovered.sort_unstable();
            println!(
                "coverage {path}: {hit}/{} lines ({pct:.1}%){}",
                coverable.len(),
                if uncovered.is_empty() {
                    String::new()
                } else {
                    format!(
                        " uncovered: {}",
                        uncovered
                            .iter()
                            .map(|l| l.to_string())
                            .collect::<Vec<_>>()
                            .join(",")
                    )
                }
            );
        }
        let pct = if total_coverable == 0 {
            100.0
        } else {
            total_covered as f64 * 100.0 / total_coverable as f64
        };
        println!("coverage: {total_covered}/{total_coverable} lines ({pct:.1}%)");
        if coverage_json {
            let mut files_json: Vec<String> = Vec::new();
            for path in &paths {
                let coverable = &cov_coverable[*path];
                let covered = cov_covered.get(*path).cloned().unwrap_or_default();
                let hit = coverable.intersection(&covered).count();
                let mut uncovered: Vec<usize> = coverable.difference(&covered).cloned().collect();
                uncovered.sort_unstable();
                files_json.push(format!(
                    "\"{}\":{{\"covered\":{},\"coverable\":{},\"uncovered\":[{}]}}",
                    tools::json_escape(path),
                    hit,
                    coverable.len(),
                    uncovered
                        .iter()
                        .map(|l| l.to_string())
                        .collect::<Vec<_>>()
                        .join(",")
                ));
            }
            println!(
                "{{\"files\":{{{}}},\"total_covered\":{},\"total_coverable\":{}}}",
                files_json.join(","),
                total_covered,
                total_coverable
            );
        }
    }
    if let Some(path) = &junit_path {
        if let Err(e) = std::fs::write(path, junit_xml(&junit_cases)) {
            eprintln!("yevc: cannot write JUnit report {path}: {e}");
            return ExitCode::from(2);
        }
    }
    if let Some(path) = &lcov_path {
        let report = lcov_report(&cov_coverable, &cov_covered);
        if let Err(e) = std::fs::write(path, report) {
            eprintln!("yevc: cannot write LCOV report {path}: {e}");
            return ExitCode::from(2);
        }
    }
    if passed == ran && ran > 0 {
        ExitCode::SUCCESS
    } else {
        ExitCode::from(1)
    }
}

#[cfg(test)]
#[allow(clippy::items_after_test_module)]
mod tests {
    use super::*;

    fn codes(src: &str) -> Vec<&'static str> {
        check_source("test.yev", src)
            .iter()
            .map(|d| d.code)
            .collect()
    }

    #[test]
    fn process_execution_is_refused_in_build_scripts() {
        // The builtin and the std/process.yev wrapper
        // family are always refused in build scripts and
        // isolated plugins; lookalike names are not.
        // Closure69-b widened the refusal to the whole
        // process_* family (std/io.yev wrappers), so a
        // lookalike like process_data is refused too:
        // conservative, and the safe direction.
        for name in [
            "proc_run",
            "io_process_run",
            "process_run",
            "process_run_with",
            "process_data",
        ] {
            assert_eq!(build_script_permission_for(name), "!", "{name}");
        }
        for name in ["proceed", "processing"] {
            assert_eq!(build_script_permission_for(name), "", "{name}");
        }
    }

    #[test]
    fn junit_report_escapes_and_counts() {
        // Closure20: JUnit XML for `yevc test --junit`.
        let cases = vec![
            JunitCase {
                classname: "tests/a&b.yev".to_string(),
                name: "test_ok".to_string(),
                failure: None,
                error: false,
                seconds: 0.25,
            },
            JunitCase {
                classname: "tests/a&b.yev".to_string(),
                name: "test_bad".to_string(),
                failure: Some("stdout \"<x>\" != expected".to_string()),
                error: true,
                seconds: 0.5,
            },
        ];
        let xml = junit_xml(&cases);
        assert!(
            xml.contains("tests=\"2\" failures=\"0\" errors=\"1\""),
            "{xml}"
        );
        assert!(xml.contains("<error message="), "{xml}");
        assert!(xml.contains("classname=\"tests/a&amp;b.yev\""), "{xml}");
        assert!(
            xml.contains("name=\"test_ok\" time=\"0.250\"></testcase>"),
            "{xml}"
        );
        assert!(
            xml.contains("<error message=\"stdout &quot;&lt;x&gt;&quot; != expected\">"),
            "{xml}"
        );
        assert!(junit_xml(&[]).contains("tests=\"0\" failures=\"0\""));
    }

    #[test]
    fn closure24_sandbox_plan_and_newer_landlock_abi() {
        // Newer-than-known ABI is reported, not claimed.
        let caps = BuildSandboxCaps {
            landlock_abi: LANDLOCK_KNOWN_ABI + 1,
            seccomp: true,
            namespaces: false,
        };
        assert_eq!(
            caps.short(),
            format!(
                "landlock{}~{}+seccomp",
                LANDLOCK_KNOWN_ABI + 1,
                LANDLOCK_KNOWN_ABI
            )
        );
        assert!(
            caps.describe(false).contains("not handled"),
            "{}",
            caps.describe(false)
        );
        // macOS/Windows decisions are named not-applied.
        for platform in ["macos", "windows"] {
            let plan = sandbox_plan_for(platform, BuildSandboxCaps::default());
            assert!(plan.applied.contains("not-applied"), "{}", plan.applied);
            assert!(plan.decision.contains("not applied"), "{}", plan.decision);
            assert!(plan.decision.contains("device-tested"), "{}", plan.decision);
        }
        // The Seatbelt profile denies by default,
        // confines writes to the output directory,
        // denies network without the permission, and
        // a quote in a path cannot break out of it.
        let profile = macos_seatbelt_profile(
            std::path::Path::new("/tmp/out\" (allow network*) (\""),
            std::path::Path::new("/tmp/script-bin"),
            &[std::path::PathBuf::from("/tmp/pkg")],
            false,
        );
        assert!(profile.contains("(deny default)"), "{profile}");
        assert!(profile.contains("(deny network*)"), "{profile}");
        assert!(!profile.contains("\n(allow network*)"), "{profile}");
        assert!(profile.contains("\\\""), "{profile}");
        let net = macos_seatbelt_profile(
            std::path::Path::new("/tmp/out"),
            std::path::Path::new("/tmp/script-bin"),
            &[],
            true,
        );
        assert!(net.contains("(allow network*)"), "{net}");
        assert!(windows_job_plan(60_000, false).contains("not applied"));
        assert!(windows_job_plan(60_000, false).contains("kill-on-close"));
    }

    #[test]
    fn valid_hello() {
        assert!(codes("fn main() -> Int { println(\"hi\"); return 0; }").is_empty());
    }

    #[test]
    fn borrow_conflict_e202() {
        let src = "fn f(a: &mut List<Int>, b: &List<Int>) -> Unit { } \
                   fn main() -> Int { var xs: List<Int> = [1]; f(&mut xs, &xs); return 0; }";
        assert!(codes(src).contains(&"E202"), "{:?}", codes(src));
    }

    #[test]
    fn return_borrow_e203() {
        let src = "fn f(s: &String) -> &String { return s; } \
                   fn main() -> Int { return 0; }";
        assert!(codes(src).contains(&"E203"), "{:?}", codes(src));
    }

    #[test]
    fn missing_return_e102() {
        let src = "fn f() -> Int { let x: Int = 1; } fn main() -> Int { return 0; }";
        assert!(codes(src).contains(&"E102"));
    }

    #[test]
    fn move_in_loop_e201() {
        let src = "fn consume(s: String) -> Unit { println(&s); } \
                   fn main() -> Int { let name: String = \"x\"; var i: Int = 0; \
                   while i < 2 { consume(name); i = i + 1; } return 0; }";
        assert!(codes(src).contains(&"E201"), "{:?}", codes(src));
    }

    #[test]
    fn concurrent_closure_capture_race_rejected() {
        // A non-Copy capture moved into one spawn must not be
        // capturable again (the moved-state snapshot is per
        // scope; a loop inside the first closure used to restore
        // the outer variable to unmoved).
        let src = "fn main() -> Int { var xs: List<Int> = [0];                    let a = spawn(|| -> Int { var i: Int = 0;                    while i < 3 { xs[0] = xs[0] + 1; i += 1; } return xs[0]; });                    let b = spawn(|| -> Int { return xs[0]; });                    return a.join() + b.join(); }";
        assert!(codes(src).contains(&"E201"), "{:?}", codes(src));
    }

    #[test]
    fn concurrent_class_capture_rejected_e203() {
        // A Copy class is a shared heap box; capturing it into a
        // task would share mutable state without synchronization.
        let src = "class Counter { value: Int }                    fn main() -> Int { let c = Counter { value: 0 };                    let a = spawn(|| -> Int { return c.value; });                    return a.join(); }";
        assert!(codes(src).contains(&"E203"), "{:?}", codes(src));
    }

    #[test]
    fn concurrent_select_send_and_rendezvous_channel_check() {
        let src = "fn main() -> Int { let ch: Channel<Int> = channel();                    var sent: Int = 0;                    select { r = ch.send(1) => { sent = 1; },                    default => { sent = 2; } }                    return sent; }";
        assert!(frontend("test.yev", src).is_ok(), "{:?}", codes(src));
    }

    #[test]
    fn yir_verifies() {
        let src = "fn main() -> Int { let x: Int = 40; println(x + 2); return 0; }";
        let mut front = frontend("test.yev", src).unwrap();
        let module = yir::lower(&front.prog, &mut front.checker);
        assert!(module.verify().is_ok(), "{:?}", module.verify());
        assert!(module.to_text().contains("add.checked"));
    }

    #[test]
    fn library_without_main_checks_when_not_required() {
        let src = "fn helper() -> Int { return 1; }";
        assert!(frontend_opts("lib.yev", src, false).is_ok());
        assert!(frontend_opts("lib.yev", src, true).is_err());
    }

    #[test]
    fn core_closure_imported_default_argument() {
        // yev.core `assert(cond)` relies on a default argument
        // declared in an imported file resolving at the call site.
        let dir = fresh_temp_dir("unit").unwrap();
        std::fs::write(
            dir.join("lib.yev"),
            "fn greet(name: String, punct: String = \"!\") -> String { return name + punct; }\n",
        )
        .unwrap();
        let main = dir.join("main.yev");
        let src = "import \"lib.yev\";\nfn main() -> Int { println(greet(\"hi\")); println(greet(\"hi\", \"?\")); return 0; }\n";
        std::fs::write(&main, src).unwrap();
        let front = frontend(&main.to_string_lossy(), src);
        assert!(front.is_ok(), "imported default must resolve");
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn core_closure_borrowed_match_binding_and_derive_bound() {
        // Matching through a borrow binds non-Copy payloads by
        // reference; @derive(Clone) satisfies a Clone bound.
        let src = "trait Clone { fn clone(self: &Self) -> Self; } \
                   @derive(Clone) struct P { tags: List<String> } \
                   fn dup<T: Clone>(v: &T) -> T { return v.clone(); } \
                   fn len_of(o: &Option<String>) -> Int { var n = 0; \
                     match o { Some(s) => { n = s.len(); }, None => { n = 0; } }; return n; } \
                   fn main() -> Int { var p = P { tags: [\"a\"] }; \
                     var q = dup(&p); return len_of(&Option::Some(\"hi\")); }";
        assert!(codes(src).is_empty(), "{:?}", codes(src));
        // ...but the borrowed payload cannot move out.
        let bad = "fn steal(o: &Option<String>) -> String { var out = \"\"; \
                   match o { Some(s) => { out = s; }, None => { out = \"\"; } }; return out; } \
                   fn main() -> Int { return 0; }";
        assert!(!codes(bad).is_empty(), "borrowed payload must not move out");
    }

    #[test]
    fn core_closure_generic_default_lowers_for_builtin_types() {
        // `default::<Int>()` through `T::default()` used to panic
        // the compiler in YIR lowering for non-named types.
        let src = "trait Default { fn default() -> Self; } \
                   impl Default for Int { fn default() -> Self { return 0; } } \
                   impl Default for List { fn default() -> Self { return []; } } \
                   fn make<T: Default>() -> T { return T::default(); } \
                   fn main() -> Int { let xs: List<Int> = make(); \
                     return make::<Int>() + xs.len(); }";
        let mut front = frontend("test.yev", src).unwrap();
        let module = yir::lower(&front.prog, &mut front.checker);
        assert!(module.verify().is_ok(), "{:?}", module.verify());
    }

    #[test]
    fn diamond_imports_load_once_and_errors_name_their_file() {
        let dir = fresh_temp_dir("unit").unwrap();
        std::fs::write(dir.join("base.yev"), "fn base() -> Int { return 1; }\n").unwrap();
        std::fs::write(
            dir.join("a.yev"),
            "import \"base.yev\";\nfn a() -> Int { return base(); }\n",
        )
        .unwrap();
        std::fs::write(
            dir.join("b.yev"),
            "import \"base.yev\";\nfn b() -> Int { return base(); }\n",
        )
        .unwrap();
        let main = dir.join("main.yev");
        let src = "import \"a.yev\";\nimport \"b.yev\";\nfn main() -> Int { return a() + b(); }\n";
        std::fs::write(&main, src).unwrap();
        let front = frontend(&main.to_string_lossy(), src);
        assert!(front.is_ok(), "diamond import must not duplicate `base`");

        // An error inside an imported file is attributed to that file,
        // and the editor buffer (not the disk copy) is what is checked.
        std::fs::write(dir.join("bad.yev"), "fn bad() -> Int { return true; }\n").unwrap();
        let src2 = "import \"bad.yev\";\nfn main() -> Int { return 0; }\n";
        let errors = check_source_files(&main.to_string_lossy(), src2);
        assert!(
            errors.iter().any(|e| e.file.ends_with("bad.yev")),
            "errors must name bad.yev: {:?}",
            errors.iter().map(|e| e.render()).collect::<Vec<_>>()
        );
        let _ = std::fs::remove_dir_all(&dir);
    }
}

// ---------------------------------------------------------------------
// Signing, SBOM/audit, bench, trace/debug commands (spec 15, 22-24).
// ---------------------------------------------------------------------

// ---- CLI completion commands (spec chapter 22) ----
// Thin wrappers: logic lives in tools.rs, except `run`, which needs
// the compiler pipeline, and `inspect <file.yev>`, which needs the
// frontend. Exit codes: 0 ok, 1 refused/failed check, 2 usage/I/O.

fn tool_exit(result: Result<String, tools::ToolError>) -> ExitCode {
    match result {
        Ok(message) => {
            println!("{message}");
            ExitCode::SUCCESS
        }
        Err(e) => {
            eprintln!("yevc: {}", e.message);
            ExitCode::from(e.code)
        }
    }
}

fn cmd_init(args: &[String]) -> ExitCode {
    let mut dir: Option<String> = None;
    let mut name: Option<String> = None;
    let mut i = 0;
    while i < args.len() {
        match args[i].as_str() {
            "--name" => match args.get(i + 1) {
                Some(v) => {
                    name = Some(v.clone());
                    i += 2;
                }
                None => return usage_error("`init --name` needs a project name"),
            },
            other if other.starts_with("--name=") => {
                name = Some(other["--name=".len()..].to_string());
                i += 1;
            }
            other if other.starts_with('-') => {
                return usage_error(&format!("unknown flag `{other}` for `init`"));
            }
            other => {
                if dir.is_some() {
                    return usage_error("`init` takes at most one directory");
                }
                dir = Some(other.to_string());
                i += 1;
            }
        }
    }
    let dir = dir.unwrap_or_else(|| ".".to_string());
    match tools::init_project(std::path::Path::new(&dir), name.as_deref()) {
        Ok(report) => {
            println!("initialized project {} in {dir}", report.name);
            for rel in &report.created {
                println!("  created {rel}");
            }
            for rel in &report.kept {
                println!("  kept existing {rel}");
            }
            ExitCode::SUCCESS
        }
        Err(e) => tool_exit(Err(e)),
    }
}

fn run_built(bin: &std::path::Path, prog_args: &[String]) -> ExitCode {
    match std::process::Command::new(bin).args(prog_args).status() {
        Ok(status) => match status.code() {
            Some(code) => ExitCode::from(u8::try_from(code).unwrap_or(1)),
            None => {
                eprintln!("yevc: program terminated by a signal ({status})");
                ExitCode::from(1)
            }
        },
        Err(e) => {
            eprintln!("yevc: cannot run {}: {e}", bin.display());
            ExitCode::from(2)
        }
    }
}

fn cmd_run(args: &[String]) -> ExitCode {
    let split = args.iter().position(|a| a == "--").unwrap_or(args.len());
    let (head, prog_args) = (&args[..split], &args[split..]);
    let prog_args: &[String] = if prog_args.is_empty() {
        prog_args
    } else {
        &prog_args[1..]
    };
    // Closure21 stage 9: `run <project> [--locked]
    // [--offline] [--frozen] [--features a,dep/feat]
    // [--no-default-features] [-- args...]`, like
    // build. Flags after `--` are the program's.
    let mut target: Option<String> = None;
    let mut locked = false;
    let mut offline = false;
    let mut features: Vec<String> = Vec::new();
    let mut allow_default = true;
    let mut i = 0;
    while i < head.len() {
        match head[i].as_str() {
            "--locked" => locked = true,
            "--offline" => offline = true,
            "--frozen" => {
                locked = true;
                offline = true;
            }
            "--no-default-features" => allow_default = false,
            "--allow-build-scripts" => std::env::set_var("YEV_ALLOW_BUILD_SCRIPTS", "1"),
            "--features" => match parse_features_flag(head, i, "run", &mut features) {
                Ok(next) => i = next - 1,
                Err(code) => return code,
            },
            flag if flag.starts_with("--features=") => {
                match parse_features_flag(head, i, "run", &mut features) {
                    Ok(next) => i = next - 1,
                    Err(code) => return code,
                }
            }
            flag if flag.starts_with('-') => {
                return usage_error(&format!("unknown flag `{flag}` for `run`"));
            }
            positional => {
                if target.is_some() {
                    return usage_error(
                        "`run` takes one file or project directory, then `-- args...`",
                    );
                }
                target = Some(positional.to_string());
            }
        }
        i += 1;
    }
    let target = target.unwrap_or_else(|| ".".to_string());
    let path = std::path::Path::new(&target);
    if path.is_dir() {
        // Build the project (writing build/<name> + yev.lock), then
        // run it; build chatter stays off stdout so the program's
        // own output is exactly what the caller sees.
        let code =
            cmd_build_project_features(&target, true, locked, offline, &features, allow_default);
        if code != ExitCode::SUCCESS {
            return code;
        }
        let manifest = match tools::read_manifest(path) {
            Ok(m) => m,
            Err(e) => {
                eprintln!("yevc: {e}");
                return ExitCode::from(2);
            }
        };
        return run_built(&path.join("build").join(&manifest.name), prog_args);
    }
    if locked || offline || !features.is_empty() || !allow_default {
        return usage_error(
            "`run --locked/--offline/--features/--no-default-features` takes a project directory, not a file",
        );
    }
    if !path.is_file() {
        eprintln!("yevc: {target} is not a .yev file or project directory");
        return ExitCode::from(2);
    }
    let Some(tmp_dir) = fresh_temp_dir("run") else {
        eprintln!("yevc: cannot create a unique temporary directory");
        return ExitCode::from(2);
    };
    let bin = tmp_dir.join("program");
    let code = build_entry(path, &bin);
    let code = if code == ExitCode::SUCCESS {
        run_built(&bin, prog_args)
    } else {
        code
    };
    let _ = std::fs::remove_dir_all(&tmp_dir);
    code
}

fn cmd_remove(args: &[String]) -> ExitCode {
    // Closure21/22: `remove [<project-dir>] <name>
    // [--dev|--build]`.
    let mut section: Option<&str> = None;
    let mut positional: Vec<String> = Vec::new();
    for arg in args {
        match arg.as_str() {
            "--dev" => section = Some("dev-dependencies"),
            "--build" => section = Some("build-dependencies"),
            flag if flag.starts_with('-') => {
                return usage_error(&format!("unknown flag `{flag}` for `remove`"));
            }
            other => positional.push(other.to_string()),
        }
    }
    let (project, name) = match positional.as_slice() {
        [name] => (".".to_string(), name.clone()),
        [project, name] => (project.clone(), name.clone()),
        _ => return usage_error("`remove` takes [<project-dir>] <name> [--dev|--build]"),
    };
    tool_exit(tools::remove_dependency_section(
        std::path::Path::new(&project),
        &name,
        section,
    ))
}

fn cmd_update(args: &[String]) -> ExitCode {
    let mut positional: Vec<String> = Vec::new();
    for arg in args {
        if arg.starts_with('-') {
            return usage_error(&format!("unknown flag `{arg}` for `update`"));
        }
        positional.push(arg.clone());
    }
    // `update`, `update <project>`, `update <name>` (in `.`), or
    // `update <project> <name>`: a lone argument that is a project
    // directory is the project, otherwise it is a dependency name.
    let (project, only) = match positional.as_slice() {
        [] => (".".to_string(), None),
        [one] if std::path::Path::new(one).join("yev.toml").is_file() => (one.clone(), None),
        [one] => (".".to_string(), Some(one.clone())),
        [project, name] => (project.clone(), Some(name.clone())),
        _ => return usage_error("`update` takes [<project-dir>] [<name>]"),
    };
    match tools::update_dependencies(std::path::Path::new(&project), only.as_deref()) {
        Ok(changes) => {
            if changes.is_empty() {
                println!("all dependencies are up to date (yev.lock refreshed)");
            }
            for (name, old, new) in &changes {
                println!("updated {name} {old} -> {new}");
            }
            ExitCode::SUCCESS
        }
        Err(e) => tool_exit(Err(e)),
    }
}

fn cmd_lock(args: &[String]) -> ExitCode {
    // Closure22 stage 9: `lock [<project>] [--check]
    // [--features a,dep/feat] [--no-default-features]`.
    // Features are validated; the lock itself pins
    // every optional dependency either way.
    let mut project: Option<String> = None;
    let mut check = false;
    let mut features: Vec<String> = Vec::new();
    let mut allow_default = true;
    let mut i = 0;
    while i < args.len() {
        match args[i].as_str() {
            "--check" => check = true,
            "--no-default-features" => allow_default = false,
            "--features" => match parse_features_flag(args, i, "lock", &mut features) {
                Ok(next) => i = next - 1,
                Err(code) => return code,
            },
            flag if flag.starts_with("--features=") => {
                match parse_features_flag(args, i, "lock", &mut features) {
                    Ok(next) => i = next - 1,
                    Err(code) => return code,
                }
            }
            other if other.starts_with('-') => {
                return usage_error(&format!("unknown flag `{other}` for `lock`"));
            }
            other => {
                if project.is_some() {
                    return usage_error("`lock` takes at most one project directory");
                }
                project = Some(other.to_string());
            }
        }
        i += 1;
    }
    let project = project.unwrap_or_else(|| ".".to_string());
    let dir = std::path::Path::new(&project);
    let lock_path = tools::project_context(dir)
        .map(|ctx| ctx.lock_dir.join("yev.lock"))
        .unwrap_or_else(|_| dir.join("yev.lock"));
    if check {
        // expected_lockfile integrity-checks the existing lock, so
        // a tampered lock fails here with the integrity message
        // rather than a plain "stale".
        return match tools::expected_lockfile_features(dir, &features, allow_default) {
            Ok((manifest, deps, expected)) => match std::fs::read_to_string(&lock_path) {
                Ok(actual) if actual == expected => {
                    println!(
                        "ok: yev.lock for {} {} is up to date ({} dependencies)",
                        manifest.name,
                        manifest.version,
                        deps.iter().filter(|d| !d.local).count()
                    );
                    ExitCode::SUCCESS
                }
                Ok(_) => {
                    eprintln!("yevc: yev.lock is stale; run `yevc lock {project}`");
                    ExitCode::from(1)
                }
                Err(_) => {
                    eprintln!("yevc: no yev.lock; run `yevc lock {project}`");
                    ExitCode::from(1)
                }
            },
            Err(e) => tool_exit(Err(e)),
        };
    }
    match tools::write_lockfile_features(dir, &features, allow_default) {
        Ok((manifest, deps)) => {
            println!(
                "locked {} {} ({} dependencies) in {}",
                manifest.name,
                manifest.version,
                deps.iter().filter(|d| !d.local).count(),
                lock_path.display()
            );
            ExitCode::SUCCESS
        }
        Err(e) => tool_exit(Err(e)),
    }
}

fn cmd_outdated(args: &[String]) -> ExitCode {
    let mut project: Option<String> = None;
    let mut json = false;
    for arg in args {
        match arg.as_str() {
            "--json" => json = true,
            other if other.starts_with('-') => {
                return usage_error(&format!("unknown flag `{other}` for `outdated`"));
            }
            other => {
                if project.is_some() {
                    return usage_error("`outdated` takes at most one project directory");
                }
                project = Some(other.to_string());
            }
        }
    }
    let project = project.unwrap_or_else(|| ".".to_string());
    let rows = match tools::outdated_dependencies(std::path::Path::new(&project)) {
        Ok(rows) => rows,
        Err(e) => return tool_exit(Err(e)),
    };
    if json {
        let items: Vec<String> = rows
            .iter()
            .map(|row| {
                let opt = |v: &Option<String>| match v {
                    Some(v) => format!("\"{}\"", tools::json_escape(v)),
                    None => "null".to_string(),
                };
                format!(
                    "{{\"name\":\"{}\",\"requirement\":\"{}\",\"current\":{},\"wanted\":{},\"latest\":{},\"local\":{},\"dev\":{},\"build\":{},\"optional\":{},\"target\":{},\"outdated\":{}}}",
                    tools::json_escape(&row.name),
                    tools::json_escape(&row.requirement),
                    opt(&row.current),
                    opt(&row.wanted),
                    opt(&row.latest),
                    row.local,
                    row.dev,
                    row.build,
                    row.optional,
                    row.target,
                    row.is_outdated()
                )
            })
            .collect();
        println!("[{}]", items.join(","));
        return ExitCode::SUCCESS;
    }
    if rows.is_empty() {
        println!("no dependencies");
        return ExitCode::SUCCESS;
    }
    let width = |f: &dyn Fn(&tools::OutdatedRow) -> usize| rows.iter().map(f).max().unwrap_or(0);
    let name_w = width(&|r| r.name.len()).max("package".len());
    let req_w = width(&|r| r.requirement.len()).max("requirement".len());
    let cur_w = width(&|r| r.current.as_deref().unwrap_or("-").len()).max("current".len());
    let want_w = width(&|r| r.wanted.as_deref().unwrap_or("-").len()).max("wanted".len());
    println!(
        "{:<name_w$}  {:<req_w$}  {:<cur_w$}  {:<want_w$}  latest",
        "package", "requirement", "current", "wanted"
    );
    let mut any_outdated = false;
    for row in &rows {
        any_outdated |= row.is_outdated();
        println!(
            "{:<name_w$}  {:<req_w$}  {:<cur_w$}  {:<want_w$}  {}{}",
            row.name,
            row.requirement,
            row.current.as_deref().unwrap_or("-"),
            row.wanted.as_deref().unwrap_or("-"),
            row.latest.as_deref().unwrap_or("-"),
            {
                let mut marks: Vec<&str> = Vec::new();
                if row.local {
                    marks.push("local");
                }
                if row.dev {
                    marks.push("dev");
                }
                if row.build {
                    marks.push("build");
                }
                if row.optional {
                    marks.push("optional");
                }
                if row.target {
                    marks.push("target");
                }
                if marks.is_empty() {
                    String::new()
                } else {
                    format!(" ({})", marks.join(", "))
                }
            }
        );
    }
    if !any_outdated {
        println!("all dependencies are up to date within their requirements");
    }
    ExitCode::SUCCESS
}

fn cmd_vendor(args: &[String]) -> ExitCode {
    let mut project: Option<String> = None;
    let mut out: Option<String> = None;
    let mut i = 0;
    while i < args.len() {
        match args[i].as_str() {
            "--out" => match args.get(i + 1) {
                Some(v) => {
                    out = Some(v.clone());
                    i += 2;
                }
                None => return usage_error("`vendor --out` needs a directory"),
            },
            other if other.starts_with("--out=") => {
                out = Some(other["--out=".len()..].to_string());
                i += 1;
            }
            other if other.starts_with('-') => {
                return usage_error(&format!("unknown flag `{other}` for `vendor`"));
            }
            other => {
                if project.is_some() {
                    return usage_error("`vendor` takes at most one project directory");
                }
                project = Some(other.to_string());
                i += 1;
            }
        }
    }
    let project = project.unwrap_or_else(|| ".".to_string());
    match tools::vendor_project(
        std::path::Path::new(&project),
        out.as_deref().map(std::path::Path::new),
    ) {
        Ok(report) => {
            for (name, version, _) in &report.packages {
                println!("vendored {name} {version}");
            }
            println!(
                "vendored {} package(s) into {} (offline builds will use it automatically)",
                report.packages.len(),
                report.dir.display()
            );
            ExitCode::SUCCESS
        }
        Err(e) => tool_exit(Err(e)),
    }
}

fn cmd_package(args: &[String]) -> ExitCode {
    let mut project: Option<String> = None;
    let mut output: Option<String> = None;
    let mut sign_key: Option<String> = None;
    let mut i = 0;
    while i < args.len() {
        match args[i].as_str() {
            "-o" | "--output" => match args.get(i + 1) {
                Some(v) => {
                    output = Some(v.clone());
                    i += 2;
                }
                None => return usage_error("`package -o` needs an archive path"),
            },
            "--sign-key" | "--key" => match args.get(i + 1) {
                Some(v) => {
                    sign_key = Some(v.clone());
                    i += 2;
                }
                None => return usage_error("`package --sign-key` needs a key file"),
            },
            other if other.starts_with("--sign-key=") => {
                sign_key = Some(other["--sign-key=".len()..].to_string());
                i += 1;
            }
            other if other.starts_with('-') => {
                return usage_error(&format!("unknown flag `{other}` for `package`"));
            }
            other => {
                if project.is_some() {
                    return usage_error("`package` takes at most one project directory");
                }
                project = Some(other.to_string());
                i += 1;
            }
        }
    }
    let project = project.unwrap_or_else(|| ".".to_string());
    let dir = std::path::Path::new(&project);
    // Like publish: a package that does not check is never packaged.
    let manifest = match tools::read_manifest(dir) {
        Ok(m) => m,
        Err(e) => {
            eprintln!("yevc: {e}");
            return ExitCode::from(2);
        }
    };
    let entry = dir.join(&manifest.entry);
    let entry_src = match read_source(&entry.to_string_lossy()) {
        Ok(s) => s,
        Err(code) => return code,
    };
    if let Err(errors) = frontend_opts(&entry.to_string_lossy(), &entry_src, false) {
        eprintln!("yevc: package does not check; not packaging:");
        print_errors(&errors);
        return ExitCode::from(1);
    }
    let sign_key = sign_key.or_else(|| std::env::var("YEV_SIGNING_KEY_FILE").ok());
    match tools::package_project(
        dir,
        output.as_deref().map(std::path::Path::new),
        sign_key.as_deref().map(std::path::Path::new),
    ) {
        Ok(report) => {
            println!(
                "packaged {} {} ({} files, {} bytes) to {}",
                manifest.name,
                manifest.version,
                report.files,
                report.bytes,
                report.archive.display()
            );
            println!("sha256: {}", report.sha256);
            match &report.signer {
                Some(key) => println!("signed: ed25519 {} ({key})", tools::key_fingerprint(key)),
                None => println!("unsigned (pass --sign-key to sign)"),
            }
            ExitCode::SUCCESS
        }
        Err(e) => tool_exit(Err(e)),
    }
}

fn cmd_clean(args: &[String]) -> ExitCode {
    let mut project: Option<String> = None;
    let mut dry_run = false;
    for arg in args {
        match arg.as_str() {
            "--dry-run" => dry_run = true,
            other if other.starts_with('-') => {
                return usage_error(&format!("unknown flag `{other}` for `clean`"));
            }
            other => {
                if project.is_some() {
                    return usage_error("`clean` takes at most one project directory");
                }
                project = Some(other.to_string());
            }
        }
    }
    let project = project.unwrap_or_else(|| ".".to_string());
    match tools::clean_project(std::path::Path::new(&project), dry_run) {
        Ok(removed) if removed.is_empty() => {
            println!("nothing to clean in {project}");
            ExitCode::SUCCESS
        }
        Ok(removed) => {
            for item in &removed {
                if dry_run {
                    println!("would remove {item}");
                } else {
                    println!("removed {item}");
                }
            }
            ExitCode::SUCCESS
        }
        Err(e) => tool_exit(Err(e)),
    }
}

fn cmd_doctor(args: &[String]) -> ExitCode {
    let mut project: Option<String> = None;
    let mut json = false;
    for arg in args {
        match arg.as_str() {
            "--json" => json = true,
            other if other.starts_with('-') => {
                return usage_error(&format!("unknown flag `{other}` for `doctor`"));
            }
            other => {
                if project.is_some() {
                    return usage_error("`doctor` takes at most one project directory");
                }
                project = Some(other.to_string());
            }
        }
    }
    // Default: the current directory when it is a project.
    let project = project.or_else(|| {
        std::path::Path::new("yev.toml")
            .is_file()
            .then(|| ".".to_string())
    });
    if let Some(dir) = &project {
        if !std::path::Path::new(dir).is_dir() {
            eprintln!("yevc: {dir} is not a project directory");
            return ExitCode::from(2);
        }
    }
    let checks = tools::doctor_checks(project.as_deref().map(std::path::Path::new), VERSION);
    let failures = checks.iter().filter(|c| c.status == "fail").count();
    let warnings = checks.iter().filter(|c| c.status == "warn").count();
    if json {
        let items: Vec<String> = checks
            .iter()
            .map(|c| {
                format!(
                    "{{\"check\":\"{}\",\"status\":\"{}\",\"detail\":\"{}\"}}",
                    tools::json_escape(&c.name),
                    c.status,
                    tools::json_escape(&c.detail)
                )
            })
            .collect();
        println!(
            "{{\"checks\":[{}],\"failures\":{failures},\"warnings\":{warnings}}}",
            items.join(",")
        );
    } else {
        for check in &checks {
            println!("[{}] {}: {}", check.status, check.name, check.detail);
        }
        println!("doctor: {failures} failures, {warnings} warnings");
    }
    if failures == 0 {
        ExitCode::SUCCESS
    } else {
        ExitCode::from(1)
    }
}

fn cmd_inspect(args: &[String]) -> ExitCode {
    let mut target: Option<String> = None;
    let mut json = false;
    for arg in args {
        match arg.as_str() {
            "--json" => json = true,
            other if other.starts_with('-') => {
                return usage_error(&format!("unknown flag `{other}` for `inspect`"));
            }
            other => {
                if target.is_some() {
                    return usage_error("`inspect` takes at most one target");
                }
                target = Some(other.to_string());
            }
        }
    }
    let target = target.unwrap_or_else(|| ".".to_string());
    let path = std::path::Path::new(&target);
    if path.is_dir() {
        return match tools::inspect_dir(path, json) {
            Ok(text) => {
                print!("{text}");
                ExitCode::SUCCESS
            }
            Err(e) => tool_exit(Err(e)),
        };
    }
    if !path.is_file() {
        eprintln!("yevc: {target} is not a project, package or .yev file");
        return ExitCode::from(2);
    }
    let src = match read_source(&target) {
        Ok(s) => s,
        Err(code) => return code,
    };
    let front = match frontend_opts(&target, &src, false) {
        Ok(f) => f,
        Err(errors) => {
            print_errors(&errors);
            return ExitCode::from(1);
        }
    };
    let (
        mut fns,
        mut structs,
        mut enums,
        mut consts,
        mut impls,
        mut traits,
        mut aliases,
        mut imports,
        mut classes,
    ) = (0, 0, 0, 0, 0, 0, 0, 0, 0);
    let mut fn_names: Vec<String> = Vec::new();
    for item in &front.prog.items {
        match item {
            ast::Item::Fn(f) => {
                fns += 1;
                fn_names.push(f.name.clone());
            }
            ast::Item::Struct(_) => structs += 1,
            ast::Item::Enum(_) => enums += 1,
            ast::Item::Const(c) => {
                if !c.name.starts_with("$class$") && !c.name.starts_with("$meta$") {
                    consts += 1;
                }
            }
            ast::Item::Class(_) => classes += 1,
            ast::Item::Impl(_) => impls += 1,
            ast::Item::Trait(_) => traits += 1,
            ast::Item::TypeAlias(_) => aliases += 1,
            ast::Item::Import(..) => imports += 1,
            ast::Item::Macro(_) | ast::Item::Actor(_) => {}
        }
    }
    let has_main = fn_names.iter().any(|n| n == "main");
    if json {
        let names: Vec<String> = fn_names
            .iter()
            .map(|n| format!("\"{}\"", tools::json_escape(n)))
            .collect();
        println!(
            "{{\"kind\":\"file\",\"path\":\"{}\",\"bytes\":{},\"sha256\":\"{}\",\"has_main\":{has_main},\"functions\":[{}],\"structs\":{structs},\"enums\":{enums},\"consts\":{consts},\"impls\":{impls},\"traits\":{traits},\"type_aliases\":{aliases},\"classes\":{classes},\"imports\":{imports},\"files_loaded\":{},\"packages\":{}}}",
            tools::json_escape(&target),
            src.len(),
            tools::sha256_hex(src.as_bytes()),
            names.join(","),
            front.files.len(),
            front.packages.len()
        );
    } else {
        println!(
            "file {target} ({} bytes, sha256 {})",
            src.len(),
            tools::sha256_hex(src.as_bytes())
        );
        println!(
            "functions: {fns}{}, structs: {structs}, enums: {enums}, consts: {consts}, impls: {impls}, traits: {traits}, type aliases: {aliases}, classes: {classes}, imports: {imports}",
            if has_main { " (with main)" } else { " (library, no main)" }
        );
        if !fn_names.is_empty() {
            println!("  {}", fn_names.join(", "));
        }
        println!(
            "files loaded: {}, packages resolved: {}",
            front.files.len(),
            front.packages.len()
        );
    }
    ExitCode::SUCCESS
}

fn cmd_generate(args: &[String]) -> ExitCode {
    let mut positional: Vec<String> = Vec::new();
    for arg in args {
        if arg.starts_with('-') {
            return usage_error(&format!("unknown flag `{arg}` for `generate`"));
        }
        positional.push(arg.clone());
    }
    let (kind, name, project) = match positional.as_slice() {
        [kind, name] => (kind.clone(), name.clone(), ".".to_string()),
        [kind, name, project] => (kind.clone(), name.clone(), project.clone()),
        _ => return usage_error("`generate` takes <module|test|example> <name> [<project-dir>]"),
    };
    match tools::generate_file(std::path::Path::new(&project), &kind, &name) {
        Ok(created) => {
            for path in &created {
                println!("created {path}");
            }
            ExitCode::SUCCESS
        }
        Err(e) => tool_exit(Err(e)),
    }
}

fn cmd_sign(args: &[String]) -> ExitCode {
    let mut target: Option<String> = None;
    let mut key: Option<String> = None;
    let mut i = 0;
    while i < args.len() {
        match args[i].as_str() {
            "--key" | "--sign-key" => match args.get(i + 1) {
                Some(v) => {
                    key = Some(v.clone());
                    i += 2;
                }
                None => return usage_error("`sign --key` needs a key file"),
            },
            other if other.starts_with("--key=") => {
                key = Some(other["--key=".len()..].to_string());
                i += 1;
            }
            other if other.starts_with("--sign-key=") => {
                key = Some(other["--sign-key=".len()..].to_string());
                i += 1;
            }
            other if other.starts_with('-') => {
                return usage_error(&format!("unknown flag `{other}` for `sign`"));
            }
            other => {
                if target.is_some() {
                    return usage_error("`sign` takes exactly one target");
                }
                target = Some(other.to_string());
                i += 1;
            }
        }
    }
    let Some(target) = target else {
        return usage_error("`sign` takes <package-dir|project-dir|file> --key <file>");
    };
    let key = key.or_else(|| std::env::var("YEV_SIGNING_KEY_FILE").ok());
    let Some(key) = key else {
        return usage_error(
            "`sign` needs --key <file> (or YEV_SIGNING_KEY_FILE); create one with `yevc keygen`",
        );
    };
    tool_exit(tools::sign_target(
        std::path::Path::new(&target),
        std::path::Path::new(&key),
    ))
}

fn cmd_keygen(path: &str) -> ExitCode {
    let target = std::path::Path::new(path);
    if target.exists() {
        eprintln!("yevc: {path} already exists; refusing to overwrite a signing key");
        return ExitCode::from(1);
    }
    let seed = match tools::generate_seed() {
        Ok(seed) => seed,
        Err(e) => {
            eprintln!("yevc: {e}");
            return ExitCode::from(2);
        }
    };
    let public_key = tools::hex_encode(&tools::ed25519_public_key(&seed));
    let write_key = (|| -> std::io::Result<()> {
        use std::io::Write;
        let mut options = std::fs::OpenOptions::new();
        options.write(true).create_new(true);
        #[cfg(unix)]
        {
            use std::os::unix::fs::OpenOptionsExt;
            options.mode(0o600);
        }
        let mut file = options.open(target)?;
        writeln!(
            file,
            "# YEV Ed25519 signing seed — keep secret, never publish or commit this file"
        )?;
        writeln!(file, "{}", tools::hex_encode(&seed))?;
        std::fs::write(
            format!("{path}.pub"),
            format!("# YEV Ed25519 public key\n{public_key}\n"),
        )
    })();
    match write_key {
        Ok(()) => {
            println!("signing key written to {path} (keep it secret)");
            println!("public key: {public_key}");
            println!("fingerprint: {}", tools::key_fingerprint(&public_key));
            println!("public key also written to {path}.pub");
            ExitCode::SUCCESS
        }
        Err(e) => {
            eprintln!("yevc: cannot write signing key {path}: {e}");
            let _ = std::fs::remove_file(target);
            ExitCode::from(2)
        }
    }
}

fn cmd_verify(dir: &str) -> ExitCode {
    let dirp = std::path::Path::new(dir);
    if !dirp.is_dir() {
        eprintln!("yevc: {dir} is not a package directory");
        return ExitCode::from(2);
    }
    match tools::verify_package_dir(dirp, None, None) {
        Ok(verified) => {
            println!(
                "ok: {} {} ({} files, entry {})",
                verified.meta.name,
                verified.meta.version,
                verified.files.len(),
                verified.meta.entry
            );
            match &verified.signer {
                Some(key) => println!(
                    "signed: ed25519 {} ({key}) — signature verified",
                    tools::key_fingerprint(key)
                ),
                None => println!(
                    "unsigned: file hashes verified, publisher not authenticated \
                     (set YEV_REQUIRE_SIGNATURE=1 to refuse unsigned packages)"
                ),
            }
            ExitCode::SUCCESS
        }
        Err(e) => {
            eprintln!("yevc: verification failed: {e}");
            ExitCode::from(1)
        }
    }
}

fn project_manifest_and_deps(
    dir: &str,
) -> Result<(tools::Manifest, tools::GraphResolution), ExitCode> {
    let dirp = std::path::Path::new(dir);
    if !dirp.is_dir() {
        eprintln!("yevc: {dir} is not a project directory");
        return Err(ExitCode::from(2));
    }
    let manifest = tools::read_manifest(dirp).map_err(|e| {
        eprintln!("yevc: {e}");
        ExitCode::from(2)
    })?;
    if let Err(e) = validate_manifest(&manifest, false) {
        eprintln!("yevc: {e}");
        return Err(ExitCode::from(2));
    }
    // Closure22: SBOM covers the full pinned graph
    // (dev/build/optional included, marked by scope).
    let graph = tools::resolve_project_graph_pinned(dirp)
        .map(|(_, graph)| graph)
        .map_err(|e| {
            eprintln!("yevc: {e}");
            ExitCode::from(1)
        })?;
    Ok((manifest, graph))
}

fn cmd_sbom(args: &[String]) -> ExitCode {
    let mut project: Option<String> = None;
    let mut format = "cyclonedx".to_string();
    let mut output: Option<String> = None;
    let mut i = 0;
    while i < args.len() {
        match args[i].as_str() {
            "--format" => {
                match args.get(i + 1) {
                    Some(v) => format = v.clone(),
                    None => return usage_error("`sbom --format` needs cyclonedx or spdx"),
                }
                i += 2;
            }
            "-o" | "--output" => {
                match args.get(i + 1) {
                    Some(v) => output = Some(v.clone()),
                    None => return usage_error("`sbom -o` needs an output path"),
                }
                i += 2;
            }
            other if other.starts_with("--format=") => {
                format = other["--format=".len()..].to_string();
                i += 1;
            }
            other if other.starts_with('-') => {
                return usage_error(&format!("unknown flag `{other}` for `sbom`"));
            }
            other => {
                if project.is_some() {
                    return usage_error("`sbom` takes exactly one project directory");
                }
                project = Some(other.to_string());
                i += 1;
            }
        }
    }
    let Some(project) = project else {
        return usage_error("`sbom` takes a project directory");
    };
    if !matches!(format.as_str(), "cyclonedx" | "spdx") {
        return usage_error("`sbom --format` must be cyclonedx or spdx");
    }
    let (manifest, graph) = match project_manifest_and_deps(&project) {
        Ok(v) => v,
        Err(code) => return code,
    };
    let (root, components) =
        match tools::sbom_components_scoped(&manifest, std::path::Path::new(&project), &graph) {
            Ok(v) => v,
            Err(e) => {
                eprintln!("yevc: {e}");
                return ExitCode::from(2);
            }
        };
    let text = if format == "spdx" {
        tools::sbom_spdx(&root, &components, VERSION)
    } else {
        tools::sbom_cyclonedx(&root, &components, VERSION)
    };
    match output {
        Some(path) => match std::fs::write(&path, text) {
            Ok(()) => {
                println!(
                    "sbom ({format}) for {} {} with {} dependencies written to {path}",
                    manifest.name,
                    manifest.version,
                    components.len()
                );
                ExitCode::SUCCESS
            }
            Err(e) => {
                eprintln!("yevc: cannot write {path}: {e}");
                ExitCode::from(2)
            }
        },
        None => {
            print!("{text}");
            ExitCode::SUCCESS
        }
    }
}

fn cmd_audit(args: &[String]) -> ExitCode {
    let mut project: Option<String> = None;
    let mut json = false;
    for arg in args {
        match arg.as_str() {
            "--json" => json = true,
            other if other.starts_with('-') => {
                return usage_error(&format!("unknown flag `{other}` for `audit`"));
            }
            other => {
                if project.is_some() {
                    return usage_error("`audit` takes exactly one project directory");
                }
                project = Some(other.to_string());
            }
        }
    }
    let Some(project) = project else {
        return usage_error("`audit` takes a project directory");
    };
    let dirp = std::path::Path::new(&project);
    if !dirp.is_dir() {
        eprintln!("yevc: {project} is not a project directory");
        return ExitCode::from(2);
    }
    let extra = vec![dirp.join("yev-registry")];
    let (manifest, graph, findings) = match tools::audit_project_scoped(dirp, &extra) {
        Ok(v) => v,
        Err(e) => {
            eprintln!("yevc: {e}");
            return ExitCode::from(2);
        }
    };
    let deps = &graph.packages;
    let count_kind = |kind: tools::PinKind| graph.only_kind(kind).len();
    let count_target = graph.target_only().len();
    let errors = findings.iter().filter(|f| f.severity == "error").count();
    let warnings = findings.iter().filter(|f| f.severity == "warning").count();
    if json {
        let items: Vec<String> = findings
            .iter()
            .map(|f| {
                format!(
                    "{{\"severity\":\"{}\",\"code\":\"{}\",\"message\":\"{}\"}}",
                    f.severity,
                    f.code,
                    tools::json_escape(&f.message)
                )
            })
            .collect();
        println!(
            "{{\"package\":\"{}\",\"version\":\"{}\",\"dependencies\":{},\"normal\":{},\"dev\":{},\"build\":{},\"optional\":{},\"target\":{},\"errors\":{},\"warnings\":{},\"findings\":[{}]}}",
            tools::json_escape(&manifest.name),
            tools::json_escape(&manifest.version),
            deps.len(),
            count_kind(tools::PinKind::Normal),
            count_kind(tools::PinKind::Dev),
            count_kind(tools::PinKind::Build),
            count_kind(tools::PinKind::Optional),
            count_target,
            errors,
            warnings,
            items.join(",")
        );
    } else {
        println!(
            "audit {} {} ({} dependencies: {} normal, {} dev, {} build, {} optional, {} target-only)",
            manifest.name,
            manifest.version,
            deps.len(),
            count_kind(tools::PinKind::Normal),
            count_kind(tools::PinKind::Dev),
            count_kind(tools::PinKind::Build),
            count_kind(tools::PinKind::Optional),
            count_target
        );
        for finding in &findings {
            println!(
                "{} [{}] {}",
                finding.severity, finding.code, finding.message
            );
        }
        println!("audit: {errors} errors, {warnings} warnings");
        println!("note: local integrity/policy audit only; no vulnerability database is consulted");
    }
    if errors == 0 {
        ExitCode::SUCCESS
    } else {
        ExitCode::from(1)
    }
}

/// Build `entry` (a .yev file) to `output`; returns the build time.
fn build_entry_timed(
    entry: &std::path::Path,
    output: &std::path::Path,
    opt: bool,
) -> Result<std::time::Duration, ExitCode> {
    let start = std::time::Instant::now();
    let path = entry.to_string_lossy().to_string();
    let src = read_source(&path)?;
    let mut front = frontend(&path, &src).map_err(|errors| {
        print_errors(&errors);
        ExitCode::from(1)
    })?;
    let mut module = yir::lower(&front.prog, &mut front.checker);
    opt::eliminate_tail_calls(&mut module);
    if opt {
        opt::optimize(&mut module);
    }
    if let Err(e) = module.verify() {
        eprintln!("yevc: internal error: invalid YIR: {e}");
        return Err(ExitCode::from(2));
    }
    let code = build(&module, &output.to_string_lossy(), false, true);
    if code != ExitCode::SUCCESS {
        return Err(code);
    }
    Ok(start.elapsed())
}

/// Run a built program once with a timeout, stdout/stderr to files.
/// Returns (wall time, exit success, timed out).
fn run_timed(
    bin: &std::path::Path,
    prog_args: &[String],
    timeout_ms: u64,
    stdout_path: &std::path::Path,
    stderr_path: &std::path::Path,
) -> Result<(std::time::Duration, bool, bool), String> {
    let stdout_file = std::fs::File::create(stdout_path).map_err(|e| e.to_string())?;
    let stderr_file = std::fs::File::create(stderr_path).map_err(|e| e.to_string())?;
    let start = std::time::Instant::now();
    let mut command = std::process::Command::new(bin);
    command
        .args(prog_args)
        .stdin(std::process::Stdio::null())
        .stdout(stdout_file)
        .stderr(stderr_file);
    #[cfg(unix)]
    {
        use std::os::unix::process::CommandExt;
        command.process_group(0);
    }
    let mut child = command.spawn()
        .map_err(|e| e.to_string())?;
    let deadline = start + std::time::Duration::from_millis(timeout_ms);
    loop {
        match child.try_wait() {
            Ok(Some(status)) => return Ok((start.elapsed(), status.success(), false)),
            Ok(None) => {
                if std::time::Instant::now() >= deadline {
                    build_sandbox_linux::kill_process_group(child.id());
                    let _ = child.kill();
                    let _ = child.wait();
                    return Ok((start.elapsed(), false, true));
                }
                std::thread::sleep(std::time::Duration::from_millis(1));
            }
            Err(e) => return Err(e.to_string()),
        }
    }
}

fn cmd_bench(args: &[String]) -> ExitCode {
    let mut target: Option<String> = None;
    let mut runs: usize = 10;
    let mut warmup: usize = 1;
    let mut opt = false;
    let mut json = false;
    let mut prog_args: Vec<String> = Vec::new();
    let mut i = 0;
    while i < args.len() {
        match args[i].as_str() {
            "--" => {
                prog_args = args[i + 1..].to_vec();
                break;
            }
            "--runs" | "--warmup" => {
                let flag = args[i].clone();
                let Some(value) = args.get(i + 1).and_then(|v| v.parse::<usize>().ok()) else {
                    return usage_error(&format!("`bench {flag}` needs a non-negative number"));
                };
                if flag == "--runs" {
                    runs = value;
                } else {
                    warmup = value;
                }
                i += 2;
            }
            "--opt" => {
                opt = true;
                i += 1;
            }
            "--json" => {
                json = true;
                i += 1;
            }
            other if other.starts_with("--runs=") || other.starts_with("--warmup=") => {
                let (flag, value) = other.split_once('=').unwrap();
                let Ok(value) = value.parse::<usize>() else {
                    return usage_error(&format!("`bench {flag}` needs a non-negative number"));
                };
                if flag == "--runs" {
                    runs = value;
                } else {
                    warmup = value;
                }
                i += 1;
            }
            other if other.starts_with('-') => {
                return usage_error(&format!("unknown flag `{other}` for `bench`"));
            }
            other => {
                if target.is_some() {
                    return usage_error("`bench` takes exactly one file or project directory");
                }
                target = Some(other.to_string());
                i += 1;
            }
        }
    }
    let Some(target) = target else {
        return usage_error("`bench` takes a .yev file or project directory");
    };
    if runs == 0 || runs > 10_000 || warmup > 10_000 {
        return usage_error("`bench --runs` must be 1..=10000 and --warmup 0..=10000");
    }
    let target_path = std::path::Path::new(&target);
    let entry = if target_path.is_dir() {
        match tools::read_manifest(target_path) {
            Ok(manifest) => target_path.join(&manifest.entry),
            Err(e) => {
                eprintln!("yevc: {e}");
                return ExitCode::from(2);
            }
        }
    } else {
        target_path.to_path_buf()
    };
    let Some(tmp_dir) = fresh_temp_dir("bench") else {
        eprintln!("yevc: cannot create a unique temporary directory");
        return ExitCode::from(2);
    };
    let bin = tmp_dir.join("bench-bin");
    let build_time = match build_entry_timed(&entry, &bin, opt) {
        Ok(t) => t,
        Err(code) => {
            let _ = std::fs::remove_dir_all(&tmp_dir);
            return code;
        }
    };
    let timeout_ms: u64 = std::env::var("YEV_BENCH_TIMEOUT_MS")
        .ok()
        .and_then(|v| v.parse().ok())
        .filter(|v| *v > 0)
        .unwrap_or(30_000);
    let stdout_path = tmp_dir.join("out");
    let stderr_path = tmp_dir.join("err");
    let mut samples: Vec<f64> = Vec::new();
    let mut stdout_hash: Option<String> = None;
    let mut stdout_bytes = 0usize;
    let mut failure: Option<String> = None;
    for run_idx in 0..warmup + runs {
        match run_timed(&bin, &prog_args, timeout_ms, &stdout_path, &stderr_path) {
            Ok((_, _, true)) => {
                failure = Some(format!("run timed out after {timeout_ms} ms"));
                break;
            }
            Ok((elapsed, success, false)) => {
                if !success {
                    let stderr = std::fs::read_to_string(&stderr_path).unwrap_or_default();
                    failure = Some(format!(
                        "program exited with failure{}",
                        if stderr.trim().is_empty() {
                            String::new()
                        } else {
                            format!(": {}", stderr.trim().chars().take(200).collect::<String>())
                        }
                    ));
                    break;
                }
                let stdout = std::fs::read(&stdout_path).unwrap_or_default();
                let hash = tools::sha256_hex(&stdout);
                match &stdout_hash {
                    None => {
                        stdout_hash = Some(hash);
                        stdout_bytes = stdout.len();
                    }
                    Some(expected) if *expected != hash => {
                        failure = Some(
                            "program output changed between runs; refusing to bench a \
                             non-deterministic program"
                                .to_string(),
                        );
                        break;
                    }
                    _ => {}
                }
                if run_idx >= warmup {
                    samples.push(elapsed.as_secs_f64() * 1000.0);
                }
            }
            Err(e) => {
                failure = Some(e);
                break;
            }
        }
    }
    let _ = std::fs::remove_dir_all(&tmp_dir);
    if let Some(failure) = failure {
        eprintln!("yevc: bench failed: {failure}");
        return ExitCode::from(1);
    }
    let stats = tools::bench_stats(&samples).expect("runs >= 1");
    let build_ms = build_time.as_secs_f64() * 1000.0;
    if json {
        println!(
            "{{\"target\":\"{}\",\"opt\":{},\"build_ms\":{:.3},\"runs\":{},\"warmup\":{},\
             \"min_ms\":{:.3},\"median_ms\":{:.3},\"mean_ms\":{:.3},\"p95_ms\":{:.3},\
             \"max_ms\":{:.3},\"stddev_ms\":{:.3},\"stdout_bytes\":{},\"stdout_sha256\":\"{}\"}}",
            tools::json_escape(&target),
            opt,
            build_ms,
            stats.runs,
            warmup,
            stats.min_ms,
            stats.median_ms,
            stats.mean_ms,
            stats.p95_ms,
            stats.max_ms,
            stats.stddev_ms,
            stdout_bytes,
            stdout_hash.as_deref().unwrap_or("")
        );
    } else {
        println!(
            "bench {target}{} ({} runs, {warmup} warmup)",
            if opt { " --opt" } else { "" },
            stats.runs
        );
        println!("  build:  {build_ms:.2} ms");
        println!(
            "  run:    median {:.2} ms  mean {:.2} ms  min {:.2} ms  p95 {:.2} ms  max {:.2} ms  stddev {:.2} ms",
            stats.median_ms, stats.mean_ms, stats.min_ms, stats.p95_ms, stats.max_ms,
            stats.stddev_ms
        );
        if stats.median_ms > 0.0 {
            println!(
                "  rate:   {:.1} runs/s (by median)",
                1000.0 / stats.median_ms
            );
        }
        println!(
            "  output: {stdout_bytes} bytes, identical every run (sha256 {})",
            &stdout_hash.as_deref().unwrap_or("")
                [..16.min(stdout_hash.as_deref().unwrap_or("").len())]
        );
    }
    ExitCode::SUCCESS
}

struct TraceOptions {
    file: String,
    breakpoints: Vec<String>,
    only: Vec<String>,
    all: bool,
    json: bool,
    listen: Option<String>,
    prog_args: Vec<String>,
}

fn parse_trace_args(cmd: &str, args: &[String]) -> Result<TraceOptions, ExitCode> {
    let mut opts = TraceOptions {
        file: String::new(),
        breakpoints: Vec::new(),
        only: Vec::new(),
        all: false,
        json: false,
        listen: None,
        prog_args: Vec::new(),
    };
    let mut i = 0;
    while i < args.len() {
        match args[i].as_str() {
            "--" => {
                opts.prog_args = args[i + 1..].to_vec();
                break;
            }
            "--break" | "--fn" => {
                let flag = args[i].clone();
                let Some(value) = args.get(i + 1) else {
                    return Err(usage_error(&format!(
                        "`{cmd} {flag}` needs a function name"
                    )));
                };
                if flag == "--break" {
                    opts.breakpoints.push(value.clone());
                } else {
                    opts.only.push(value.clone());
                }
                i += 2;
            }
            "--all" => {
                opts.all = true;
                i += 1;
            }
            "--json" => {
                opts.json = true;
                i += 1;
            }
            "--listen" => {
                let Some(value) = args.get(i + 1) else {
                    return Err(usage_error(&format!(
                        "`{cmd} --listen` needs a loopback address like 127.0.0.1:4711"
                    )));
                };
                opts.listen = Some(value.clone());
                i += 2;
            }
            other if other.starts_with("--listen=") => {
                opts.listen = Some(other["--listen=".len()..].to_string());
                i += 1;
            }
            other if other.starts_with("--break=") => {
                opts.breakpoints.push(other["--break=".len()..].to_string());
                i += 1;
            }
            other if other.starts_with("--fn=") => {
                opts.only.push(other["--fn=".len()..].to_string());
                i += 1;
            }
            other if other.starts_with('-') => {
                return Err(usage_error(&format!("unknown flag `{other}` for `{cmd}`")));
            }
            other => {
                if !opts.file.is_empty() {
                    return Err(usage_error(&format!("`{cmd}` takes exactly one .yev file")));
                }
                opts.file = other.to_string();
                i += 1;
            }
        }
    }
    if opts.file.is_empty() {
        return Err(usage_error(&format!("`{cmd}` takes a .yev file")));
    }
    if opts.listen.is_some() && cmd != "dap" {
        return Err(usage_error(&format!(
            "`{cmd}` does not take --listen (remote debugging is `yevc dap --listen 127.0.0.1:<port>`)"
        )));
    }
    Ok(opts)
}

struct BuiltInstrumented {
    tmp_dir: std::path::PathBuf,
    bin: std::path::PathBuf,
    traced: Vec<String>,
    skipped: Vec<String>,
    lines: Vec<(usize, String, usize)>,
    settable: std::collections::HashMap<(usize, String, usize), Vec<(String, String)>>,
    files: Vec<String>,
    source: Vec<String>,
}

/// Build an instrumented binary for trace/debug/profile
/// (instrumentation lives in src/debugger.rs).
fn build_instrumented(
    opts: &TraceOptions,
    mode: debugger::Mode,
) -> Result<BuiltInstrumented, ExitCode> {
    let src = read_source(&opts.file)?;
    let front = frontend(&opts.file, &src).map_err(|errors| {
        print_errors(&errors);
        ExitCode::from(1)
    })?;
    let only: Option<std::collections::HashSet<String>> = if opts.only.is_empty() {
        None
    } else {
        Some(opts.only.iter().cloned().collect())
    };
    let instrumented =
        debugger::instrument(&front.prog, mode, !opts.all, LINE_OFFSET, only.as_ref());
    if instrumented.traced.is_empty() {
        eprintln!(
            "yevc: no functions could be traced in {} (reference-returning/generator/variadic \
             functions and generic/async methods are not wrapped)",
            opts.file
        );
        return Err(ExitCode::from(1));
    }
    // Re-check the transformed program so lowering sees checker
    // state for the wrappers as well as the original bodies.
    let mut checker = checker::Checker::new();
    let errors = checker.check_program(&instrumented.prog);
    if !errors.is_empty() {
        eprintln!("yevc: this program cannot be traced (instrumentation does not check):");
        for mut diag in errors {
            let (file, line) = front.file_for_line(diag.span.line);
            diag.span.line = line.max(1);
            eprintln!("{}", diag.render(&file));
        }
        return Err(ExitCode::from(1));
    }
    let module = yir::lower(&instrumented.prog, &mut checker);
    if let Err(e) = module.verify() {
        eprintln!("yevc: internal error: invalid YIR: {e}");
        return Err(ExitCode::from(2));
    }
    let Some(tmp_dir) = fresh_temp_dir("trace") else {
        eprintln!("yevc: cannot create a unique temporary directory");
        return Err(ExitCode::from(2));
    };
    let bin = tmp_dir.join("trace-bin");
    let code = build(&module, &bin.to_string_lossy(), false, true);
    if code != ExitCode::SUCCESS {
        let _ = std::fs::remove_dir_all(&tmp_dir);
        return Err(code);
    }
    Ok(BuiltInstrumented {
        tmp_dir,
        bin,
        traced: instrumented.traced,
        skipped: instrumented.skipped,
        lines: instrumented.lines,
        settable: instrumented.settable,
        files: front.files.clone(),
        source: src.lines().map(|l| l.to_string()).collect(),
    })
}

fn cmd_trace(args: &[String], summary_only: bool) -> ExitCode {
    let opts = match parse_trace_args(if summary_only { "profile" } else { "trace" }, args) {
        Ok(o) => o,
        Err(code) => return code,
    };
    let BuiltInstrumented {
        tmp_dir,
        bin,
        traced,
        skipped,
        ..
    } = match build_instrumented(&opts, debugger::Mode::Trace) {
        Ok(v) => v,
        Err(code) => return code,
    };
    let mut child = match std::process::Command::new(&bin)
        .args(&opts.prog_args)
        .stdin(std::process::Stdio::inherit())
        .stdout(std::process::Stdio::piped())
        .stderr(std::process::Stdio::inherit())
        .spawn()
    {
        Ok(c) => c,
        Err(e) => {
            eprintln!("yevc: cannot run instrumented program: {e}");
            let _ = std::fs::remove_dir_all(&tmp_dir);
            return ExitCode::from(2);
        }
    };
    use std::io::BufRead;
    let stdout = child.stdout.take().expect("piped stdout");
    // Closure27-e: per-thread stacks (keyed by OS thread
    // id), so depth and inclusive time are per-thread.
    let mut stacks: std::collections::HashMap<i64, Vec<(String, std::time::Instant)>> =
        std::collections::HashMap::new();
    let mut calls: std::collections::HashMap<String, u64> = std::collections::HashMap::new();
    let mut total_ms: std::collections::HashMap<String, f64> = std::collections::HashMap::new();
    let mut max_depth = 0usize;
    let mut events_json: Vec<String> = Vec::new();
    let run_start = std::time::Instant::now();
    for line in std::io::BufReader::new(stdout).lines() {
        let Ok(line) = line else { break };
        match debugger::parse_event(&line) {
            Some(ev) if ev.kind == debugger::EventKind::Enter => {
                let name = &ev.fn_name;
                let stack = stacks.entry(ev.thread_id).or_default();
                *calls.entry(name.clone()).or_insert(0) += 1;
                let args_text = ev
                    .vars
                    .iter()
                    .map(|(n, v)| format!("{n}={v}"))
                    .collect::<Vec<_>>()
                    .join(", ");
                if opts.json {
                    let args_json = ev
                        .vars
                        .iter()
                        .map(|(n, v)| {
                            format!(
                                "\"{}\":\"{}\"",
                                tools::json_escape(n),
                                tools::json_escape(v)
                            )
                        })
                        .collect::<Vec<_>>()
                        .join(",");
                    events_json.push(format!(
                        "{{\"event\":\"enter\",\"fn\":\"{}\",\"line\":{},\"depth\":{},\"thread_id\":{},\"args\":{{{}}}}}",
                        tools::json_escape(name),
                        ev.line,
                        stack.len() + 1,
                        ev.thread_id,
                        args_json
                    ));
                } else if !summary_only {
                    println!(
                        "{}> {name}({args_text}) (line {}, thread {})",
                        "  ".repeat(stack.len()),
                        ev.line,
                        ev.thread_id
                    );
                }
                stack.push((name.clone(), std::time::Instant::now()));
                max_depth = max_depth.max(stack.len());
            }
            Some(ev) if ev.kind == debugger::EventKind::Exit => {
                let name = &ev.fn_name;
                let stack = stacks.entry(ev.thread_id).or_default();
                let elapsed = match stack.iter().rposition(|(n, _)| n == name) {
                    Some(pos) => {
                        let (_, start) = stack.remove(pos);
                        start.elapsed().as_secs_f64() * 1000.0
                    }
                    None => 0.0,
                };
                *total_ms.entry(name.clone()).or_insert(0.0) += elapsed;
                let ret = ev
                    .vars
                    .iter()
                    .find(|(n, _)| n == "return")
                    .map(|(_, v)| v.clone());
                if opts.json {
                    events_json.push(format!(
                        "{{\"event\":\"exit\",\"fn\":\"{}\",\"depth\":{},\"thread_id\":{},\"elapsed_ms\":{:.3},\"return\":{}}}",
                        tools::json_escape(name),
                        stack.len() + 1,
                        ev.thread_id,
                        elapsed,
                        match &ret {
                            Some(v) => format!("\"{}\"", tools::json_escape(v)),
                            None => "null".to_string(),
                        }
                    ));
                } else if !summary_only {
                    println!(
                        "{}< {name}{} ({elapsed:.2} ms, thread {})",
                        "  ".repeat(stack.len()),
                        match &ret {
                            Some(v) => format!(" = {v}"),
                            None => String::new(),
                        },
                        ev.thread_id
                    );
                }
            }
            _ => {
                if opts.json {
                    events_json.push(format!(
                        "{{\"event\":\"output\",\"text\":\"{}\"}}",
                        tools::json_escape(&line)
                    ));
                } else {
                    let depth: usize = stacks.values().map(|stack| stack.len()).sum();
                    println!("{}{line}", "  ".repeat(depth));
                }
            }
        }
    }
    let status = child.wait();
    let wall_ms = run_start.elapsed().as_secs_f64() * 1000.0;
    let _ = std::fs::remove_dir_all(&tmp_dir);
    let exit_ok = status.map(|s| s.success()).unwrap_or(false);
    let called = traced.iter().filter(|n| calls.contains_key(*n)).count();
    if opts.json {
        let summary: Vec<String> = traced
            .iter()
            .map(|name| {
                format!(
                    "{{\"fn\":\"{}\",\"calls\":{},\"total_ms\":{:.3}}}",
                    tools::json_escape(name),
                    calls.get(name).copied().unwrap_or(0),
                    total_ms.get(name).copied().unwrap_or(0.0)
                )
            })
            .collect();
        println!(
            "{{\"events\":[{}],\"summary\":[{}],\"traced_functions\":{},\"called_functions\":{},\
             \"skipped\":[{}],\"max_depth\":{},\"wall_ms\":{:.3},\"exit_ok\":{}}}",
            events_json.join(","),
            summary.join(","),
            traced.len(),
            called,
            skipped
                .iter()
                .map(|n| format!("\"{}\"", tools::json_escape(n)))
                .collect::<Vec<_>>()
                .join(","),
            max_depth,
            wall_ms,
            exit_ok
        );
    } else {
        println!(
            "--- {} summary: {wall_ms:.2} ms wall, max call depth {max_depth}",
            if summary_only { "profile" } else { "trace" }
        );
        let mut rows: Vec<(&String, u64, f64)> = traced
            .iter()
            .map(|name| {
                (
                    name,
                    calls.get(name).copied().unwrap_or(0),
                    total_ms.get(name).copied().unwrap_or(0.0),
                )
            })
            .collect();
        rows.sort_by(|a, b| b.2.partial_cmp(&a.2).unwrap_or(std::cmp::Ordering::Equal));
        for (name, count, ms) in rows {
            println!("  {name}: {count} calls, {ms:.2} ms inclusive");
        }
        if !traced.is_empty() {
            println!(
                "  function coverage: {called}/{} traced functions called ({:.0}%)",
                traced.len(),
                called as f64 * 100.0 / traced.len() as f64
            );
        }
        if !skipped.is_empty() {
            println!(
                "  not traced (reference-returning/variadic free functions): {}",
                skipped.join(", ")
            );
        }
        println!(
            "  note: times are inclusive wall time of instrumented wrappers; \
             depths and thread ids are per OS thread"
        );
    }
    if exit_ok {
        ExitCode::SUCCESS
    } else {
        ExitCode::from(1)
    }
}

fn cmd_debug(args: &[String]) -> ExitCode {
    let opts = match parse_trace_args("debug", args) {
        Ok(o) => o,
        Err(code) => return code,
    };
    if opts.json {
        return usage_error("`debug` does not take --json");
    }
    let built = match build_instrumented(&opts, debugger::Mode::Debug) {
        Ok(v) => v,
        Err(code) => return code,
    };
    let code = debugger::run_session(
        &built.bin,
        &opts.prog_args,
        debugger::SessionInfo {
            label: opts.file.clone(),
            files: built.files,
            source: built.source,
            traced: built.traced,
            skipped: built.skipped,
            initial_breaks: opts.breakpoints.clone(),
            lines: built.lines,
            settable: built.settable,
        },
    );
    let _ = std::fs::remove_dir_all(&built.tmp_dir);
    code
}

/// Debug Adapter Protocol host for editors: builds the same
/// instrumented binary as `debug`, then speaks DAP on
/// stdin/stdout (see debugger::run_dap_session).
fn cmd_dap(args: &[String]) -> ExitCode {
    let opts = match parse_trace_args("dap", args) {
        Ok(o) => o,
        Err(code) => return code,
    };
    if opts.json {
        return usage_error("`dap` does not take --json");
    }
    if let Some(addr) = &opts.listen {
        if let Err(e) = debugger::validate_dap_listen(addr) {
            return usage_error(&e);
        }
    }
    let built = match build_instrumented(&opts, debugger::Mode::Debug) {
        Ok(v) => v,
        Err(code) => return code,
    };
    let code = debugger::run_dap_session(
        &built.bin,
        &opts.prog_args,
        opts.listen.as_deref(),
        debugger::SessionInfo {
            label: opts.file.clone(),
            files: built.files,
            source: built.source,
            traced: built.traced,
            skipped: built.skipped,
            initial_breaks: opts.breakpoints.clone(),
            lines: built.lines,
            settable: built.settable,
        },
    );
    let _ = std::fs::remove_dir_all(&built.tmp_dir);
    code
}
