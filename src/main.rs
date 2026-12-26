#![allow(dead_code)]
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
                    ast::LetChainSeg::Pattern(_, scrut) => offset_expr(scrut, delta),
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
                    ast::LetChainSeg::Pattern(_, scrut) => offset_expr(scrut, delta),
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

fn rename_bound_name(name: &str, map: &RenameMap) -> Option<String> {
    // Trait uses may be encoded `Converter$Int`.
    if let Some((base, rest)) = name.split_once('$') {
        if let Some(new) = map.get(base) {
            return Some(format!("{new}${rest}"));
        }
    }
    map.get(name).cloned()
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
            for a in args {
                rename_type(a, map);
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
        ast::Pattern::Variant(_, binds) => out.extend(binds.iter().cloned()),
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
        ast::Pattern::Variant(name, _) => {
            if let Some((owner, variant)) = name.clone().split_once("::") {
                if let Some(new) = map.get(owner) {
                    *name = format!("{new}::{variant}");
                }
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
            bound.push(name.clone());
            rename_block(body, map, bound);
            bound.pop();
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
                    ast::LetChainSeg::Pattern(_, scrut) => rename_expr(scrut, map, bound),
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
                    ast::LetChainSeg::Pattern(_, scrut) => rename_expr(scrut, map, bound),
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
                if let Some(new) = map.get(name) {
                    *name = new.clone();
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
        | ast::ExprKind::Coalesce(a, b) => {
            rename_expr(a, map, bound);
            rename_expr(b, map, bound);
        }
        ast::ExprKind::Call(callee, args) => {
            rename_expr(callee, map, bound);
            for a in args {
                rename_expr(a, map, bound);
            }
        }
        ast::ExprKind::Field(recv, _) => rename_expr(recv, map, bound),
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
                .map(|one| rename_bound_name(one, map).unwrap_or_else(|| one.to_string()))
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
        ast::Item::Fn(f) if !f.name.starts_with('$') => Some(f.name.clone()),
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
            }
            rename_fn(f, map);
        }
        ast::Item::Struct(s) => {
            if let Some(new) = map.get(&s.name) {
                s.name = new.clone();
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
                rename_fn(m, map);
            }
        }
        ast::Item::Trait(t) => {
            if let Some(new) = map.get(&t.name) {
                t.name = new.clone();
            }
            for (_, default, _) in &mut t.assoc_types {
                if let Some(d) = default {
                    rename_type(d, map);
                }
            }
            for m in &mut t.methods {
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
                rename_fn(&mut method.decl, map);
            }
            for inv in &mut c.invariants {
                rename_expr(inv, map, &mut Vec::new());
            }
        }
    }
}

/// Rewrite `alias::name` references in the importer's own
/// items to the renamed declaration `alias$name`, and
/// `alias::Type` in type position likewise.
fn rewrite_alias_refs(items: &mut [ast::Item], alias: &str) {
    fn expr(e: &mut ast::Expr, alias: &str) {
        if let ast::ExprKind::Qualified(parts) = &e.kind {
            if parts.len() == 2 && parts[0] == alias {
                e.kind = ast::ExprKind::Name(format!("{alias}${}", parts[1]));
                return;
            }
        }
        // Reuse the rename walker with an empty map for
        // traversal by handling children through a marker:
        // simpler to walk with rename_expr on a map that
        // maps nothing but recurse here for Qualified.
        match &mut e.kind {
            ast::ExprKind::Call(callee, args) => {
                expr(callee, alias);
                for a in args {
                    expr(a, alias);
                }
            }
            ast::ExprKind::Field(recv, _) => expr(recv, alias),
            ast::ExprKind::Binary(_, a, b) | ast::ExprKind::Index(a, b) => {
                expr(a, alias);
                expr(b, alias);
            }
            ast::ExprKind::Unary(_, inner)
            | ast::ExprKind::Try(inner)
            | ast::ExprKind::Await(inner) => expr(inner, alias),
            ast::ExprKind::ListLit(items) | ast::ExprKind::TupleLit(items) => {
                for i in items {
                    expr(i, alias);
                }
            }
            ast::ExprKind::StructLit(_, fields) => {
                for (_, v, _) in fields {
                    expr(v, alias);
                }
            }
            ast::ExprKind::Block(b) => block(b, alias),
            ast::ExprKind::If(cond, then, els) => {
                expr(cond, alias);
                block(then, alias);
                block(els, alias);
            }
            ast::ExprKind::Match(scrut, arms) => {
                expr(scrut, alias);
                for arm in arms {
                    if let Some(g) = &mut arm.guard {
                        expr(g, alias);
                    }
                    match &mut arm.body {
                        ast::ArmBody::Expr(e) => expr(e, alias),
                        ast::ArmBody::Block(b) => block(b, alias),
                    }
                }
            }
            ast::ExprKind::Lambda { body, .. } | ast::ExprKind::AsyncLambda { body, .. } => {
                expr(body, alias)
            }
            ast::ExprKind::GenericCall(_, _, args) => {
                for a in args {
                    expr(a, alias);
                }
            }
            _ => {}
        }
    }
    fn block(b: &mut ast::Block, alias: &str) {
        for s in &mut b.stmts {
            stmt(s, alias);
        }
        if let Some(t) = &mut b.tail {
            expr(t, alias);
        }
    }
    fn stmt(s: &mut ast::Stmt, alias: &str) {
        match s {
            ast::Stmt::Let { ty: t, value, .. } => {
                if let Some(t) = t {
                    ty(t, alias);
                }
                expr(value, alias);
            }
            ast::Stmt::Assign { place, value, .. } => {
                expr(place, alias);
                expr(value, alias);
            }
            ast::Stmt::Return(Some(e), _) => {
                expr(e, alias);
            }
            ast::Stmt::Return(None, _) => {}
            ast::Stmt::Expr(e) => expr(e, alias),
            ast::Stmt::If {
                cond, then, els, ..
            } => {
                expr(cond, alias);
                block(then, alias);
                if let Some(els) = els {
                    match &mut **els {
                        ast::StmtOrBlock::Block(b) => block(b, alias),
                        ast::StmtOrBlock::If(inner) => stmt(inner, alias),
                    }
                }
            }
            ast::Stmt::While { cond, body, .. } => {
                expr(cond, alias);
                block(body, alias);
            }
            ast::Stmt::For { from, to, body, .. } => {
                expr(from, alias);
                expr(to, alias);
                block(body, alias);
            }
            ast::Stmt::ForEach { iter, body, .. } => {
                expr(iter, alias);
                block(body, alias);
            }
            ast::Stmt::LetTuple { value, .. } => expr(value, alias),
            _ => {}
        }
    }
    fn ty(t: &mut ast::TypeExpr, alias: &str) {
        match t {
            ast::TypeExpr::Generic(name, args, span) if name == "$assoc" => {
                if let [ast::TypeExpr::Named(owner, _), ast::TypeExpr::Named(member, _)] =
                    args.as_slice()
                {
                    if owner == alias {
                        *t = ast::TypeExpr::Named(format!("{alias}${member}"), *span);
                        return;
                    }
                }
                for a in args {
                    ty(a, alias);
                }
            }
            ast::TypeExpr::Option(inner, _) | ast::TypeExpr::List(inner, _) => ty(inner, alias),
            ast::TypeExpr::Result(a, b, _) => {
                ty(a, alias);
                ty(b, alias);
            }
            ast::TypeExpr::Tuple(ts, _) => {
                for t in ts {
                    ty(t, alias);
                }
            }
            ast::TypeExpr::Generic(_, args, _) => {
                for a in args {
                    ty(a, alias);
                }
            }
            ast::TypeExpr::Fn(params, ret, _) => {
                for p in params {
                    ty(p, alias);
                }
                ty(ret, alias);
            }
            ast::TypeExpr::Ref(_, inner, _) => ty(inner, alias),
            ast::TypeExpr::Named(_, _) => {}
        }
    }
    for item in items {
        match item {
            ast::Item::Fn(f) => {
                for (_, t, _) in &mut f.params {
                    ty(t, alias);
                }
                ty(&mut f.ret, alias);
                block(&mut f.body, alias);
            }
            ast::Item::Impl(im) => {
                for m in &mut im.methods {
                    for (_, t, _) in &mut m.params {
                        ty(t, alias);
                    }
                    ty(&mut m.ret, alias);
                    block(&mut m.body, alias);
                }
            }
            ast::Item::Class(c) => {
                // `extends alias::Parent` -> the loader's
                // renamed `alias$Parent` (closure11).
                if let Some((parent, _)) = &mut c.parent {
                    if let Some(member) = parent.strip_prefix(&format!("{alias}::")) {
                        *parent = format!("{alias}${member}");
                    }
                }
                for field in &mut c.fields {
                    ty(&mut field.ty, alias);
                    if let Some(d) = &mut field.default {
                        expr(d, alias);
                    }
                }
                for method in &mut c.methods {
                    for (_, t, _) in &mut method.decl.params {
                        ty(t, alias);
                    }
                    ty(&mut method.decl.ret, alias);
                    block(&mut method.decl.body, alias);
                }
            }
            ast::Item::Struct(s) => {
                for (_, t, _) in &mut s.fields {
                    ty(t, alias);
                }
            }
            ast::Item::Const(c) => {
                ty(&mut c.ty, alias);
                expr(&mut c.value, alias);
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

struct Loader {
    /// Canonical paths on the current import chain (cycle detection).
    stack: Vec<std::path::PathBuf>,
    /// Canonical paths fully loaded: a diamond import is loaded once
    /// and later imports of it contribute no duplicate items.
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
    rich_import_counter: usize,
    /// Contract declarations harvested from plain-imported
    /// files (closure10 stage 7), seeded into every file
    /// parse so contract inheritance crosses files.
    contract_seed: parser::ContractSeed,
    harvested: std::collections::HashSet<std::path::PathBuf>,
    /// Per-file harvested seed + declaration names, so a
    /// rich (alias/names) import of an already-harvested
    /// file can still seed the renamed contracts.
    harvested_seeds:
        std::collections::HashMap<std::path::PathBuf, (parser::ContractSeed, Vec<String>)>,
    /// Files whose seed was already merged unrenamed
    /// (plain/re-export import semantics).
    harvested_plain_merged: std::collections::HashSet<std::path::PathBuf>,
    /// Closure16-e: macros exported by each harvested file
    /// (its own plus plain/re-export transitive ones) and
    /// its exported declaration names, for importers.
    harvested_macros:
        std::collections::HashMap<std::path::PathBuf, (Vec<parser::MacroDecl>, Vec<String>)>,
    macro_harvest_stack: Vec<std::path::PathBuf>,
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
            rich_import_counter: 0,
            contract_seed: parser::ContractSeed::default(),
            harvested: std::collections::HashSet::new(),
            harvested_seeds: std::collections::HashMap::new(),
            harvested_plain_merged: std::collections::HashSet::new(),
            harvested_macros: std::collections::HashMap::new(),
            macro_harvest_stack: Vec::new(),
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
            let satisfying: Vec<&(String, Option<std::path::PathBuf>)> = candidates
                .iter()
                .filter(|(version, _)| {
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
            let local_dir = manifest
                // Path dependencies are declared under
                // the alias (closure17).
                .path_dependency(alias)
                // Closure18: a dev-dependency path
                // resolves in test builds only.
                .or_else(|| {
                    if test_build() {
                        manifest.dev_path_dependency(alias)
                    } else {
                        None
                    }
                })
                .map(|path| ctx.dir.join(path))
                .or_else(|| {
                    ctx.locals()
                        .into_iter()
                        .find(|(n, _)| n == pkg)
                        .map(|(_, d)| d)
                });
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

    /// Harvest contract declarations from the imports
    /// named in `toks`, recursively (closure11: plain,
    /// re-export, alias and names imports, cfg-gated when
    /// the cfg matches this build, and `pkg:` imports
    /// resolved the same way the load resolves them).
    /// Rich imports seed the harvest renamed exactly as
    /// the loader renames their declarations. Files
    /// without contract keywords are traversed for their
    /// own imports but not parsed, so a large import
    /// graph is not double-parsed whole. Errors are
    /// ignored here: the real load reports them.
    /// Closure16-e: macros visible to the file at `importer`
    /// through its imports. Returns (seed for this file's
    /// parse, plain/re-export macros this file re-exports,
    /// plain/re-export declaration names). Plain and
    /// `pub import` bring macros under their own names;
    /// `import "x" { m as n }` brings only the listed macros
    /// (renamed); `import "x" as lib` brings them as
    /// `lib::m!(...)`, with body references to the defining
    /// file's declarations renamed to the loader's
    /// `lib$decl` form. A macro body that invokes a sibling
    /// macro works under plain import; under alias/names it
    /// is a named remainder (the sibling is not seeded
    /// under the name the body uses).
    fn harvest_macros(
        &mut self,
        importer: &std::path::Path,
        toks: &[lexer::Token],
    ) -> (Vec<parser::MacroDecl>, Vec<parser::MacroDecl>, Vec<String>) {
        let parent = importer
            .parent()
            .map(|p| p.to_path_buf())
            .unwrap_or_else(|| std::path::PathBuf::from("."));
        let ident_at = |toks: &[lexer::Token], i: usize| -> Option<String> {
            match toks.get(i).map(|t| &t.tok) {
                Some(lexer::Tok::Ident(name)) => Some(name.clone()),
                _ => None,
            }
        };
        let mut seed: Vec<parser::MacroDecl> = Vec::new();
        let mut plain_macros: Vec<parser::MacroDecl> = Vec::new();
        let mut plain_decls: Vec<String> = Vec::new();
        let mut i = 0;
        while i < toks.len() {
            let import_at = if matches!(toks[i].tok, lexer::Tok::Import) {
                Some(i)
            } else if ident_at(toks, i).as_deref() == Some("pub")
                && toks
                    .get(i + 1)
                    .is_some_and(|t| matches!(t.tok, lexer::Tok::Import))
            {
                Some(i + 1)
            } else {
                None
            };
            let Some(at) = import_at else {
                i += 1;
                continue;
            };
            let Some(lexer::Tok::Str(rel)) = toks.get(at + 1).map(|t| &t.tok).cloned() else {
                i += 1;
                continue;
            };
            let mut j = at + 2;
            let mut alias: Option<String> = None;
            let mut names: Option<Vec<(String, Option<String>)>> = None;
            if ident_at(toks, j).as_deref() == Some("as") {
                alias = ident_at(toks, j + 1);
                j += 2;
            } else if toks
                .get(j)
                .is_some_and(|t| matches!(t.tok, lexer::Tok::LBrace))
            {
                j += 1;
                let mut list = Vec::new();
                while let Some(name) = ident_at(toks, j) {
                    j += 1;
                    let mut renamed = None;
                    if ident_at(toks, j).as_deref() == Some("as") {
                        renamed = ident_at(toks, j + 1);
                        j += 2;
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
                names = Some(list);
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
                if let Some(name) = ident_at(toks, j) {
                    cfg = Some(if neg { format!("!{name}") } else { name });
                    j += 1;
                }
            }
            i = j.max(i + 1);
            if cfg.as_deref().is_some_and(|c| !cfg_matches(c)) {
                continue;
            }
            let canonical = if let Some(pkg) = rel.strip_prefix("pkg:") {
                match self.resolve_import(pkg, &parent) {
                    Ok(resolved) => match resolved.entry.canonicalize() {
                        Ok(c) => c,
                        Err(_) => continue,
                    },
                    Err(_) => continue,
                }
            } else {
                match parent.join(&rel).canonicalize() {
                    Ok(c) => c,
                    Err(_) => continue,
                }
            };
            let (exported, decls) = self.harvest_macro_file(&canonical);
            if let Some(alias) = alias {
                let map: RenameMap = decls
                    .iter()
                    .map(|d| (d.clone(), format!("{alias}${d}")))
                    .collect();
                for mut m in exported {
                    let mut bound = m.params.clone();
                    rename_expr(&mut m.body, &map, &mut bound);
                    m.name = format!("{alias}::{}", m.name);
                    seed.push(m);
                }
            } else if let Some(names) = names {
                let map: RenameMap = names
                    .iter()
                    .filter_map(|(name, renamed)| {
                        renamed.as_ref().map(|r| (name.clone(), r.clone()))
                    })
                    .collect();
                for (name, renamed) in &names {
                    if let Some(mut m) = exported.iter().find(|m| &m.name == name).cloned() {
                        let mut bound = m.params.clone();
                        rename_expr(&mut m.body, &map, &mut bound);
                        if let Some(r) = renamed {
                            m.name = r.clone();
                        }
                        seed.push(m);
                    }
                }
            } else {
                seed.extend(exported.iter().cloned());
                plain_macros.extend(exported);
                plain_decls.extend(decls);
            }
        }
        (seed, plain_macros, plain_decls)
    }

    /// Macros + declaration names one file exports to its
    /// importers: its own macros plus plain/re-export
    /// transitive ones. Cached; cycles yield what is known
    /// so far (the real load reports the cycle).
    fn harvest_macro_file(
        &mut self,
        canonical: &std::path::Path,
    ) -> (Vec<parser::MacroDecl>, Vec<String>) {
        if let Some(cached) = self.harvested_macros.get(canonical) {
            return cached.clone();
        }
        if self.macro_harvest_stack.contains(&canonical.to_path_buf()) {
            return (Vec::new(), Vec::new());
        }
        let Ok(src) = std::fs::read_to_string(canonical) else {
            return (Vec::new(), Vec::new());
        };
        if !src.contains("macro") && !src.contains("import") {
            let empty = (Vec::new(), Vec::new());
            self.harvested_macros
                .insert(canonical.to_path_buf(), empty.clone());
            return empty;
        }
        let Ok(toks) = lexer::lex(&src) else {
            return (Vec::new(), Vec::new());
        };
        self.macro_harvest_stack.push(canonical.to_path_buf());
        let (seed, plain_macros, mut decls) = self.harvest_macros(canonical, &toks);
        let mut exported = plain_macros;
        let mut file_parser = parser::Parser::new(toks);
        file_parser.set_source_name(&canonical.display().to_string());
        file_parser.seed_contracts(&self.contract_seed);
        file_parser.seed_macros(seed);
        if let Ok(prog) = file_parser.parse_program() {
            for item in &prog.items {
                if let Some(d) = decl_name(item) {
                    if !decls.contains(&d) {
                        decls.push(d);
                    }
                }
            }
            for mut m in file_parser.defined_macros() {
                m.origin = canonical.display().to_string();
                exported.push(m);
            }
        }
        self.macro_harvest_stack.pop();
        let result = (exported, decls);
        self.harvested_macros
            .insert(canonical.to_path_buf(), result.clone());
        result
    }

    fn harvest_contracts(&mut self, importer: &std::path::Path, toks: &[lexer::Token]) {
        let parent = importer
            .parent()
            .map(|p| p.to_path_buf())
            .unwrap_or_else(|| std::path::PathBuf::from("."));
        let ident_at = |toks: &[lexer::Token], i: usize| -> Option<String> {
            match toks.get(i).map(|t| &t.tok) {
                Some(lexer::Tok::Ident(name)) => Some(name.clone()),
                _ => None,
            }
        };
        let mut i = 0;
        while i < toks.len() {
            // `import "path" ...;` or `pub import "path" ...;`
            let import_at = if matches!(toks[i].tok, lexer::Tok::Import) {
                Some(i)
            } else if ident_at(toks, i).as_deref() == Some("pub")
                && toks
                    .get(i + 1)
                    .is_some_and(|t| matches!(t.tok, lexer::Tok::Import))
            {
                Some(i + 1)
            } else {
                None
            };
            let Some(at) = import_at else {
                i += 1;
                continue;
            };
            let Some(lexer::Tok::Str(rel)) = toks.get(at + 1).map(|t| &t.tok).cloned() else {
                i += 1;
                continue;
            };
            let mut j = at + 2;
            let mut alias: Option<String> = None;
            let mut names: Option<Vec<(String, Option<String>)>> = None;
            if ident_at(toks, j).as_deref() == Some("as") {
                alias = ident_at(toks, j + 1);
                j += 2;
            } else if toks
                .get(j)
                .is_some_and(|t| matches!(t.tok, lexer::Tok::LBrace))
            {
                j += 1;
                let mut list = Vec::new();
                loop {
                    let Some(name) = ident_at(toks, j) else {
                        break;
                    };
                    j += 1;
                    let mut renamed = None;
                    if ident_at(toks, j).as_deref() == Some("as") {
                        renamed = ident_at(toks, j + 1);
                        j += 2;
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
                names = Some(list);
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
                if let Some(name) = ident_at(toks, j) {
                    cfg = Some(if neg { format!("!{name}") } else { name });
                    j += 1;
                }
            }
            i = j.max(i + 1);
            if cfg.as_deref().is_some_and(|c| !cfg_matches(c)) {
                continue;
            }
            let canonical = if let Some(pkg) = rel.strip_prefix("pkg:") {
                match self.resolve_import(pkg, &parent) {
                    Ok(resolved) => match resolved.entry.canonicalize() {
                        Ok(c) => c,
                        Err(_) => continue,
                    },
                    Err(_) => continue,
                }
            } else {
                match parent.join(&rel).canonicalize() {
                    Ok(c) => c,
                    Err(_) => continue,
                }
            };
            let plain = alias.is_none() && names.is_none();
            let Some((seed, decls)) = self.harvest_contract_file(&canonical, plain) else {
                continue;
            };
            if let Some(alias) = alias {
                // Declaration names plus every contract
                // owner (transitive ancestors included):
                // the loader renames all of them to
                // `alias$Name`. Contracts whose clauses
                // mention other unmapped names are dropped
                // rather than seeded broken.
                let mut map: std::collections::HashMap<String, String> = decls
                    .iter()
                    .map(|d| (d.clone(), format!("{alias}${d}")))
                    .collect();
                for owner in seed.owner_names() {
                    map.entry(owner.clone())
                        .or_insert_with(|| format!("{alias}${owner}"));
                }
                self.contract_seed.merge(seed.renamed(&map, true));
            } else if let Some(names) = names {
                let map: std::collections::HashMap<String, String> = names
                    .iter()
                    .map(|(name, renamed)| {
                        (
                            name.clone(),
                            renamed.clone().unwrap_or_else(|| name.clone()),
                        )
                    })
                    .collect();
                self.contract_seed.merge(seed.renamed(&map, true));
            }
            // Plain/re-export imports already merged their
            // seed inside harvest_contract_file.
        }
    }

    /// Pre-parse one imported file for its contract
    /// declarations, merging them into the loader seed
    /// (plain-import semantics) and caching the file's own
    /// seed + declaration names for rich-import renaming.
    fn harvest_contract_file(
        &mut self,
        canonical: &std::path::Path,
        merge_plain: bool,
    ) -> Option<(parser::ContractSeed, Vec<String>)> {
        if let Some(cached) = self.harvested_seeds.get(canonical).cloned() {
            if merge_plain && self.harvested_plain_merged.insert(canonical.to_path_buf()) {
                self.contract_seed.merge(cached.0.clone());
            }
            return Some(cached);
        }
        if !self.harvested.insert(canonical.to_path_buf()) {
            return None;
        }
        let src = std::fs::read_to_string(canonical).ok()?;
        let toks = lexer::lex(&src).ok()?;
        self.harvest_contracts(canonical, &toks);
        // Closure batch 19: every imported file is
        // pre-parsed, not only contract-bearing ones, so
        // compile-time reflection types (struct/enum/class
        // fields) harvest across files like contracts do.
        // A file that fails this pre-parse reports its
        // error in the real load; here it simply seeds
        // nothing.
        let mut file_parser = parser::Parser::new(toks);
        file_parser.set_source_name(&canonical.display().to_string());
        file_parser.seed_contracts(&self.contract_seed);
        let prog = file_parser.parse_program().ok()?;
        let seed = file_parser.contract_seed();
        let decls: Vec<String> = prog.items.iter().filter_map(decl_name).collect();
        if merge_plain && self.harvested_plain_merged.insert(canonical.to_path_buf()) {
            self.contract_seed.merge(seed.clone());
        }
        self.harvested_seeds
            .insert(canonical.to_path_buf(), (seed.clone(), decls.clone()));
        Some((seed, decls))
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
        let src = match source {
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
        let toks = lexer::lex(&src).map_err(|errors| {
            errors
                .into_iter()
                .map(|d| FileDiag::new(display, d))
                .collect::<Vec<_>>()
        })?;
        // Contract inheritance across files: harvest the
        // imports' contract declarations before parsing
        // this file, then seed the parser with them.
        self.harvest_contracts(canonical, &toks);
        let (macro_seed, _, _) = self.harvest_macros(canonical, &toks);
        // Closure11: pre-parse this file itself (when it
        // mentions contracts) so an ancestor declared
        // later in the same file is in the seed for the
        // real parse. Errors are ignored here; the real
        // parse below reports them.
        if src.contains("requires")
            || src.contains("ensures")
            || src.contains("invariant")
            || src.contains("extends")
        {
            let mut pre_parser = parser::Parser::new(toks.clone());
            pre_parser.set_source_name(display);
            pre_parser.seed_contracts(&self.contract_seed);
            if pre_parser.parse_program().is_ok() {
                let own_seed = pre_parser.contract_seed();
                self.contract_seed.merge(own_seed);
            }
        }
        let mut file_parser = parser::Parser::new(toks);
        file_parser.set_source_name(display);
        file_parser.seed_contracts(&self.contract_seed);
        file_parser.seed_macros(macro_seed);
        let prog = file_parser
            .parse_program()
            .map_err(|e| vec![FileDiag::new(display, e)])?;
        let harvested_seed = file_parser.contract_seed();
        self.contract_seed.merge(harvested_seed);
        let parent = canonical
            .parent()
            .map(|p| p.to_path_buf())
            .unwrap_or_else(|| std::path::PathBuf::from("."));
        self.stack.push(canonical.to_path_buf());
        let mut items = Vec::new();
        let mut own_start = 0usize;
        let mut aliases: Vec<String> = Vec::new();
        let mut result: Result<(), Vec<FileDiag>> = Ok(());
        for item in prog.items {
            match item {
                ast::Item::Import(rel, span, kind, cfg) => {
                    if let Some(cfg) = &cfg {
                        if !cfg_matches(cfg) {
                            continue;
                        }
                    }
                    if let ast::ImportKind::Alias(a) = &kind {
                        aliases.push(a.clone());
                    }
                    match self.load_import_kind(&rel, span, display, &parent, &kind) {
                        Ok(sub) => {
                            items.extend(sub);
                            own_start = items.len();
                        }
                        Err(e) => {
                            result = Err(e);
                            break;
                        }
                    }
                }
                mut other => {
                    offset_item(&mut other, (file_id * LINE_OFFSET) as i64);
                    items.push(other);
                }
            }
        }
        self.stack.pop();
        result?;
        for alias in &aliases {
            let _ = own_start;
            rewrite_alias_refs(&mut items, alias);
        }
        self.done.insert(canonical.to_path_buf());
        Ok(items)
    }

    fn load_import_kind(
        &mut self,
        rel: &str,
        span: diag::Span,
        importer_display: &str,
        importer_dir: &std::path::Path,
        kind: &ast::ImportKind,
    ) -> Result<Vec<ast::Item>, Vec<FileDiag>> {
        let err = |msg: String| {
            vec![FileDiag::new(
                importer_display,
                diag::Diagnostic::new(span, "E101", msg),
            )]
        };
        let dep_path = if let Some(pkg) = rel.strip_prefix("pkg:") {
            match self.resolve_import(pkg, importer_dir) {
                Ok(resolved) => {
                    let entry = resolved.entry.clone();
                    if !self
                        .packages
                        .iter()
                        .any(|p| p.name == resolved.name && p.version == resolved.version)
                    {
                        self.packages.push(resolved);
                    }
                    entry
                }
                Err(e) => return Err(err(e)),
            }
        } else {
            importer_dir.join(rel)
        };
        let canonical = dep_path.canonicalize().map_err(|e| {
            err(format!(
                "cannot read import `{rel}` ({}): {e}",
                dep_path.display()
            ))
        })?;
        if self.stack.contains(&canonical) {
            return Err(err(format!(
                "import cycle involving `{rel}` ({})",
                dep_path.display()
            )));
        }
        let rich = matches!(kind, ast::ImportKind::Alias(_) | ast::ImportKind::Names(_));
        if self.done.contains(&canonical) && !rich {
            return Ok(Vec::new());
        }
        let was_done = self.done.contains(&canonical);
        if rich {
            // A rich import needs its own renamed copy even
            // when the file was already loaded plainly, and
            // must not mark the file plain-loaded.
            self.done.remove(&canonical);
        }
        let mut items = self.load(&dep_path.display().to_string(), &canonical, None)?;
        if rich {
            if was_done {
                self.done.insert(canonical.clone());
            } else {
                self.done.remove(&canonical);
            }
            self.rich_import_counter += 1;
            let counter = self.rich_import_counter;
            let decls: Vec<String> = items.iter().filter_map(decl_name).collect();
            let mut map: RenameMap = RenameMap::new();
            match kind {
                ast::ImportKind::Alias(alias) => {
                    for d in &decls {
                        map.insert(d.clone(), format!("{alias}${d}"));
                    }
                }
                ast::ImportKind::Names(names) => {
                    for (name, alias) in names {
                        let is_trait = items
                            .iter()
                            .any(|i| matches!(i, ast::Item::Trait(t) if &t.name == name));
                        let is_macro = self
                            .harvested_macros
                            .get(&canonical)
                            .is_some_and(|(ms, _)| ms.iter().any(|m| &m.name == name));
                        if !decls.contains(name) && !is_trait && !is_macro {
                            return Err(err(format!("import `{rel}` has no declaration `{name}`")));
                        }
                        map.insert(name.clone(), alias.clone().unwrap_or_else(|| name.clone()));
                    }
                    for d in &decls {
                        map.entry(d.clone())
                            .or_insert_with(|| format!("$import{counter}${d}"));
                    }
                }
                _ => unreachable!(),
            }
            // Identity entries need no rewriting.
            map.retain(|k, v| k != v);
            for item in &mut items {
                rename_item(item, &map);
            }
        }
        Ok(items)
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
    let mut loader = Loader::new();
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
    let mut items = loader.load(path, &canonical, Some(src))?;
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
         \x20 yevc check <file.yev> [--contracts=<level>] [--prove-contracts]\n\
         \x20 yevc emit-yir <file.yev> [--opt]\n\
         \x20 yevc emit-asm <file.yev> [--opt]\n\
         \x20 yevc emit-asm-aarch64 <file.yev> [--opt]\n\
         \x20 yevc build <file.yev> -o <output> [--opt] [--opt-stats] [--mode=debug|release|profile|sanitized|reproducible] [--lto] [--pgo=<profile.json>] [--size] [--debug-info] [--strip] [--linker=cc] [--debug-map] [--contracts=<level>]\n\
         \x20 yevc disasm <executable> [--check]\n\
         \x20 yevc build <project-dir> [--locked] [--offline] [--frozen] [--features <a,b>] [--no-default-features]\n\
         \x20 yevc new <name>\n\
         \x20 yevc init [dir] [--name <name>]\n\
         \x20 yevc run [<file.yev|project-dir>] [--contracts=<level>] [-- args...]\n\
         \x20 yevc remove [<project-dir>] <name>\n\
         \x20 yevc update [<project-dir>] [<name>]\n\
         \x20 yevc outdated [<project-dir>] [--json]\n\
         \x20 yevc vendor [<project-dir>] [--out <dir>]\n\
         \x20 yevc lock [<project-dir>] [--check]\n\
         \x20 yevc package [<project-dir>] [-o <archive.tar>] [--sign-key <file>]\n\
         \x20 yevc clean [<project-dir>] [--dry-run]\n\
         \x20 yevc doctor [<project-dir>] [--json]\n\
         \x20 yevc inspect [<project-dir|package-dir|file.yev>] [--json]\n\
         \x20 yevc generate <module|test|example> <name> [<project-dir>]\n\
         \x20 yevc sign <package-dir|project-dir|file> --key <file>\n\
         \x20 yevc fmt <file.yev> [--check | -w]\n\
         \x20 yevc lint <file.yev>\n\
         \x20 yevc doc <file.yev>\n\
         \x20 yevc test <project-dir> [--coverage] [--coverage-imports] [--coverage-json] [--filter <substr>] [--list] [--junit <path>]\n\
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
         \x20 yevc add <project-dir> <name> [<requirement>]\n\
         \x20 yevc keygen <key-file>\n\
         \x20 yevc verify <package-dir>\n\
         \x20 yevc sbom <project-dir> [--format cyclonedx|spdx] [-o <file>]\n\
         \x20 yevc audit <project-dir> [--json]\n\
         \x20 yevc bench <file.yev|project-dir> [--runs N] [--warmup N] [--opt] [--json] [-- args...]\n\
         \x20 yevc trace <file.yev> [--fn <name>] [--all] [--json] [-- args...]\n\
         \x20 yevc profile <file.yev> [--fn <name>] [--all] [--json] [-- args...]\n\
         \x20 yevc debug <file.yev> [--break <fn|line>]... [--all] [-- args...]\n\
         \x20 yevc dap <file.yev> [--all] [--listen 127.0.0.1:<port>] [-- args...]\n\
         \x20 yevc debug-native <executable> [--break <symbol>]... [--attach <pid>] [-- args...]\n\
         \x20 yevc debug-native --core <core-file> [<executable>]\n\
         \x20 yevc mobile init <dir> --name <app name> --id <com.example.app> [--platforms android,ios] [--permission camera=\"reason\"]\n\
         \x20 yevc mobile check <dir> [--json]\n\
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
        "sbom" => return cmd_sbom(rest),
        "audit" => return cmd_audit(rest),
        "bench" => return cmd_bench(rest),
        "trace" => return cmd_trace(rest, false),
        "profile" => return cmd_trace(rest, true),
        "debug" => return cmd_debug(rest),
        "dap" => return cmd_dap(rest),
        "debug-native" => return native_debug::cmd_debug_native(rest),
        "publish" => return cmd_publish_args(rest),
        "yank" => return cmd_yank_args(rest, true),
        "unyank" => return cmd_yank_args(rest, false),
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
        "new" | "lint" | "doc" | "check" => {
            if rest.len() != 1 {
                return usage_error(&format!("`{cmd}` takes exactly one argument"));
            }
            if let Some(code) = no_flags(rest) {
                return code;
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
        "add" => {
            if rest.len() != 2 && rest.len() != 3 {
                return usage_error("`add` takes <project-dir> <name> [<requirement>]");
            }
            // A requirement may start with `^`, `~`, `>`, `<`, `=`
            // or a digit; only the project/name may not be flags.
            if rest[0].starts_with('-') || rest[1].starts_with('-') {
                return usage_error("`add` takes <project-dir> <name> [<requirement>]");
            }
        }
        "fmt" => return cmd_fmt(rest),
        "test" => return cmd_test(rest),
        "build" => return cmd_build(rest),
        _ => return usage_error(&format!("unknown command `{cmd}`")),
    }
    match cmd {
        "new" => cmd_new(&rest[0]),
        "lint" => cmd_lint(&rest[0]),
        "doc" => cmd_doc(&rest[0]),
        "add" => cmd_add(&rest[0], &rest[1], rest.get(2).map(|s| s.as_str())),
        _ => {
            // check / emit-*
            let emit_opt = rest.iter().any(|a| a == "--opt");
            let path = rest
                .iter()
                .find(|a| a.as_str() != "--opt")
                .unwrap_or(&rest[0]);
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
                println!("prove: {} ensures[{}] proven", v.owner, v.clause);
            }
            contract_prove::Verdict::Refuted => {
                refuted += 1;
                println!("prove: {} ensures[{}] refuted", v.owner, v.clause);
            }
            contract_prove::Verdict::Unproven(why) => {
                unproven += 1;
                println!("prove: {} ensures[{}] unproven ({why})", v.owner, v.clause);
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
                "--features" => {
                    let Some(value) = args.get(i + 1) else {
                        return usage_error(
                            "`build --features` takes a comma-separated feature list",
                        );
                    };
                    for feature in value.split(',') {
                        let feature = feature.trim();
                        if feature.is_empty() {
                            return usage_error(
                                "`build --features` takes a comma-separated feature list",
                            );
                        }
                        features.push(feature.to_string());
                    }
                    i += 1;
                }
                other if other.starts_with("--features=") => {
                    for feature in other["--features=".len()..].split(',') {
                        let feature = feature.trim();
                        if feature.is_empty() {
                            return usage_error(
                                "`build --features` takes a comma-separated feature list",
                            );
                        }
                        features.push(feature.to_string());
                    }
                }
                other => {
                    return usage_error(&format!(
                        "unknown flag `{other}` for `build <project-dir>` (supported: --locked, --offline, --frozen, --features <a,b>, --no-default-features)"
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
    let prog = match parser::Parser::new(toks).for_formatting().parse_program() {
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

fn cmd_lint(path: &str) -> ExitCode {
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

fn cmd_build_project(dir: &str) -> ExitCode {
    cmd_build_project_opts(dir, false, false, false)
}

fn cmd_build_project_quiet(dir: &str, quiet: bool) -> ExitCode {
    cmd_build_project_opts(dir, quiet, false, false)
}

/// Build a project directory, a workspace member, or a whole
/// workspace (every member). The full dependency graph resolves
/// first (lock pins honoured, vendor/workspace/path sources
/// included) and an existing lockfile is integrity-checked before
/// anything is built: a tampered lock fails instead of being
/// silently rewritten. `--locked` also refuses a missing/stale
/// lock and never rewrites it; `--offline` forbids network fetches.
fn cmd_build_project_opts(dir: &str, quiet: bool, locked: bool, offline: bool) -> ExitCode {
    cmd_build_project_features(dir, quiet, locked, offline, &[], true)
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
    let (ctx, resolved) =
        match tools::resolve_project_graph_with_features(dirp, features, allow_default) {
            Ok(pair) => pair,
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
                if let Some(reason) = tools::lock_staleness(&ctx, lock, &resolved) {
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
            Some(ws) => tools::workspace_lockfile_text(ws, &resolved),
            None => {
                let entry_src = match std::fs::read(dirp.join(&ctx.manifest.entry)) {
                    Ok(bytes) => bytes,
                    Err(e) => {
                        eprintln!("yevc: cannot read entry: {e}");
                        return ExitCode::from(2);
                    }
                };
                tools::lockfile_text(&ctx.manifest, &entry_src, &resolved)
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
    let manifest = match tools::read_manifest(dirp) {
        Ok(m) => m,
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
    let manifest = match tools::read_manifest(dirp) {
        Ok(m) => m,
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
fn cmd_add(project: &str, name: &str, requirement: Option<&str>) -> ExitCode {
    if !tools::valid_package_name(name) {
        eprintln!("yevc: invalid package name `{name}`");
        return ExitCode::from(2);
    }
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
    // A workspace member is added by name against its local version.
    let member_version = ctx
        .locals()
        .into_iter()
        .find(|(n, _)| n == name)
        .and_then(|(_, dir)| tools::read_manifest(&dir).ok())
        .map(|m| m.version);
    let req = match requirement {
        Some(req) => req.to_string(),
        None => match &member_version {
            Some(version) => format!("^{version}"),
            None => {
                let versions = match tools::available_versions(name, &ctx.extra) {
                    Ok(v) => v,
                    Err(e) => {
                        eprintln!("yevc: cannot add `{name}`: {e}");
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
                        eprintln!("yevc: cannot add `{name}`: no published versions");
                        return ExitCode::from(1);
                    }
                }
            }
        },
    };
    let already_present = ctx
        .manifest
        .dependencies
        .iter()
        .any(|(n, existing)| n == name && *existing == req);
    // Resolve the graph with the new dependency first (even when it
    // is already declared: `add` still verifies the registry and
    // the package integrity); only then write the manifest and
    // refresh the lock.
    let mut roots = ctx.roots();
    for (manifest, manifest_dir) in &mut roots {
        if manifest_dir.canonicalize().ok() == dirp.canonicalize().ok() {
            match manifest.dependencies.iter_mut().find(|(n, _)| n == name) {
                Some(entry) => entry.1 = req.clone(),
                None => manifest.dependencies.push((name.to_string(), req.clone())),
            }
        }
    }
    let resolved = match tools::resolve_graph(&roots, &ctx.extra, &ctx.locals(), &ctx.pins()) {
        Ok(resolved) => resolved,
        Err(e) => {
            eprintln!("yevc: cannot add `{name}` {req}: {e}");
            return ExitCode::from(1);
        }
    };
    if let Some(lock) = &ctx.lock {
        if let Err(e) = tools::verify_lock_integrity(lock, &resolved) {
            eprintln!("yevc: {e}");
            return ExitCode::from(1);
        }
    }
    if already_present {
        println!("dependency {name} {req} already present");
        return ExitCode::SUCCESS;
    }
    let new_text = tools::set_dependency_text(&text, name, &req);
    if let Err(e) = std::fs::write(&toml_path, new_text) {
        eprintln!("yevc: cannot write {}: {e}", toml_path.display());
        return ExitCode::from(2);
    }
    // Refresh the lock so the new dependency is pinned immediately.
    match tools::write_lockfile(dirp) {
        Ok(_) => {
            let version = resolved
                .iter()
                .find(|p| p.name == name)
                .map(|p| p.version.clone())
                .unwrap_or_default();
            println!("added dependency {name} {req} (resolved {version})");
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
    /// dev-only package still falls through to the
    /// registry/lock exactly as before, and the graph
    /// resolver / lockfile never see dev-dependencies.
    static TEST_BUILD: std::cell::Cell<bool> =
        const { std::cell::Cell::new(false) };
}

fn test_build() -> bool {
    TEST_BUILD.with(|flag| flag.get())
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
    let mut child = std::process::Command::new(bin)
        .args(args)
        .stdin(std::process::Stdio::null())
        .stdout(stdout_file)
        .stderr(stderr_file)
        .spawn()
        .map_err(|e| e.to_string())?;
    let deadline = std::time::Instant::now() + std::time::Duration::from_millis(timeout_ms);
    loop {
        match child.try_wait() {
            Ok(Some(status)) => return Ok((status.success(), false)),
            Ok(None) => {
                if std::time::Instant::now() >= deadline {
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
            // "\tline\t<fn>\t<line>\t<file_idx>"
            if parts.len() == 5 {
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
/// silently dropped.
/// Generic/async functions and tail expressions are not
/// counted.
/// One finished test for the JUnit report (closure20):
/// classname is the test file, name the test function
/// (or file name for a program test), failure the
/// failure message when it did not pass.
struct JunitCase {
    classname: String,
    name: String,
    failure: Option<String>,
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
    let failures = cases.iter().filter(|c| c.failure.is_some()).count();
    let total: f64 = cases.iter().map(|c| c.seconds).sum();
    let mut out = String::from("<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n");
    out.push_str(&format!(
        "<testsuites tests=\"{}\" failures=\"{}\" errors=\"0\" time=\"{:.3}\">\n",
        cases.len(),
        failures,
        total
    ));
    out.push_str(&format!(
        "  <testsuite name=\"yevc test\" tests=\"{}\" failures=\"{}\" errors=\"0\" skipped=\"0\" time=\"{:.3}\">\n",
        cases.len(),
        failures,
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
                out.push_str(&format!(
                    "\n      <failure message=\"{}\">{}</failure>\n    </testcase>\n",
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
    let mut junit_path: Option<String> = None;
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
            "--junit" => {
                i += 1;
                let Some(value) = args.get(i) else {
                    return usage_error("`test --junit` takes a report path argument");
                };
                junit_path = Some(value.clone());
            }
            "--filter" => {
                i += 1;
                let Some(value) = args.get(i) else {
                    return usage_error("`test --filter` takes a substring argument");
                };
                filter = Some(value.clone());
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
        return ExitCode::from(1);
    }
    let timeout_ms: u64 = std::env::var("YEV_TEST_TIMEOUT_MS")
        .ok()
        .and_then(|v| v.parse().ok())
        .filter(|v| *v > 0)
        .unwrap_or(10_000);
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
                &[name.to_string()],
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
    if passed == ran && ran > 0 {
        ExitCode::SUCCESS
    } else {
        ExitCode::from(1)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn codes(src: &str) -> Vec<&'static str> {
        check_source("test.yev", src)
            .iter()
            .map(|d| d.code)
            .collect()
    }

    #[test]
    fn junit_report_escapes_and_counts() {
        // Closure20: JUnit XML for `yevc test --junit`.
        let cases = vec![
            JunitCase {
                classname: "tests/a&b.yev".to_string(),
                name: "test_ok".to_string(),
                failure: None,
                seconds: 0.25,
            },
            JunitCase {
                classname: "tests/a&b.yev".to_string(),
                name: "test_bad".to_string(),
                failure: Some("stdout \"<x>\" != expected".to_string()),
                seconds: 0.5,
            },
        ];
        let xml = junit_xml(&cases);
        assert!(xml.contains("tests=\"2\" failures=\"1\""), "{xml}");
        assert!(xml.contains("classname=\"tests/a&amp;b.yev\""), "{xml}");
        assert!(
            xml.contains("name=\"test_ok\" time=\"0.250\"></testcase>"),
            "{xml}"
        );
        assert!(
            xml.contains("<failure message=\"stdout &quot;&lt;x&gt;&quot; != expected\">"),
            "{xml}"
        );
        assert!(junit_xml(&[]).contains("tests=\"0\" failures=\"0\""));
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
    if head.len() > 1 {
        return usage_error("`run` takes one file or project directory, then `-- args...`");
    }
    if let Some(flag) = head.first().filter(|a| a.starts_with('-')) {
        return usage_error(&format!("unknown flag `{flag}` for `run`"));
    }
    let target = head.first().cloned().unwrap_or_else(|| ".".to_string());
    let path = std::path::Path::new(&target);
    if path.is_dir() {
        // Build the project (writing build/<name> + yev.lock), then
        // run it; build chatter stays off stdout so the program's
        // own output is exactly what the caller sees.
        let code = cmd_build_project_quiet(&target, true);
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
    let (project, name) = match args {
        [name] if !name.starts_with('-') => (".".to_string(), name.clone()),
        [project, name] if !project.starts_with('-') && !name.starts_with('-') => {
            (project.clone(), name.clone())
        }
        _ => return usage_error("`remove` takes [<project-dir>] <name>"),
    };
    tool_exit(tools::remove_dependency(
        std::path::Path::new(&project),
        &name,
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
    let mut project: Option<String> = None;
    let mut check = false;
    for arg in args {
        match arg.as_str() {
            "--check" => check = true,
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
        return match tools::expected_lockfile(dir) {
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
    match tools::write_lockfile(dir) {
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
                    "{{\"name\":\"{}\",\"requirement\":\"{}\",\"current\":{},\"wanted\":{},\"latest\":{},\"local\":{},\"outdated\":{}}}",
                    tools::json_escape(&row.name),
                    tools::json_escape(&row.requirement),
                    opt(&row.current),
                    opt(&row.wanted),
                    opt(&row.latest),
                    row.local,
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
            if row.local { " (local)" } else { "" }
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
) -> Result<(tools::Manifest, Vec<tools::ResolvedPackage>), ExitCode> {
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
    let deps = tools::resolve_project_graph(dirp)
        .map(|(_, deps)| deps)
        .map_err(|e| {
            eprintln!("yevc: {e}");
            ExitCode::from(1)
        })?;
    Ok((manifest, deps))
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
    let (manifest, deps) = match project_manifest_and_deps(&project) {
        Ok(v) => v,
        Err(code) => return code,
    };
    let (root, components) =
        match tools::sbom_components(&manifest, std::path::Path::new(&project), &deps) {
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
    let (manifest, deps, findings) = match tools::audit_project(dirp, &extra) {
        Ok(v) => v,
        Err(e) => {
            eprintln!("yevc: {e}");
            return ExitCode::from(2);
        }
    };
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
            "{{\"package\":\"{}\",\"version\":\"{}\",\"dependencies\":{},\"errors\":{},\"warnings\":{},\"findings\":[{}]}}",
            tools::json_escape(&manifest.name),
            tools::json_escape(&manifest.version),
            deps.len(),
            errors,
            warnings,
            items.join(",")
        );
    } else {
        println!(
            "audit {} {} ({} dependencies)",
            manifest.name,
            manifest.version,
            deps.len()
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
    let mut child = std::process::Command::new(bin)
        .args(prog_args)
        .stdin(std::process::Stdio::null())
        .stdout(stdout_file)
        .stderr(stderr_file)
        .spawn()
        .map_err(|e| e.to_string())?;
    let deadline = start + std::time::Duration::from_millis(timeout_ms);
    loop {
        match child.try_wait() {
            Ok(Some(status)) => return Ok((start.elapsed(), status.success(), false)),
            Ok(None) => {
                if std::time::Instant::now() >= deadline {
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
    let mut stack: Vec<(String, std::time::Instant)> = Vec::new();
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
                        "{{\"event\":\"enter\",\"fn\":\"{}\",\"line\":{},\"depth\":{},\"args\":{{{}}}}}",
                        tools::json_escape(name),
                        ev.line,
                        stack.len() + 1,
                        args_json
                    ));
                } else if !summary_only {
                    println!(
                        "{}> {name}({args_text}) (line {})",
                        "  ".repeat(stack.len()),
                        ev.line
                    );
                }
                stack.push((name.clone(), std::time::Instant::now()));
                max_depth = max_depth.max(stack.len());
            }
            Some(ev) if ev.kind == debugger::EventKind::Exit => {
                let name = &ev.fn_name;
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
                        "{{\"event\":\"exit\",\"fn\":\"{}\",\"depth\":{},\"elapsed_ms\":{:.3},\"return\":{}}}",
                        tools::json_escape(name),
                        stack.len() + 1,
                        elapsed,
                        match &ret {
                            Some(v) => format!("\"{}\"", tools::json_escape(v)),
                            None => "null".to_string(),
                        }
                    ));
                } else if !summary_only {
                    println!(
                        "{}< {name}{} ({elapsed:.2} ms)",
                        "  ".repeat(stack.len()),
                        match &ret {
                            Some(v) => format!(" = {v}"),
                            None => String::new(),
                        }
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
                    println!("{}{line}", "  ".repeat(stack.len()));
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
                "  not traced (reference-returning/generator/variadic, generic/async methods, return-only type parameters): {}",
                skipped.join(", ")
            );
        }
        println!(
            "  note: times are inclusive wall time of instrumented wrappers; \
             method exits carry no return value (deferred exit)"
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
