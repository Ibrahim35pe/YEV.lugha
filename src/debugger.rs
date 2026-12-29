//! Source-level debugger / tracer instrumentation and the
//! `yevc debug` REPL host (deepening wave 8, debugger track).
//!
//! Architecture, honestly: this is *instrumentation* debugging,
//! not ptrace. The native backend emits no DWARF/line table and
//! keeps no stable local-variable locations, so an external
//! process debugger cannot map machine state back to YEV source
//! today. Instead `yevc debug` compiles an instrumented native
//! binary from the same source: every wrapped function emits an
//! `enter` event with rendered arguments and an `exit` event
//! with the rendered return value, and (debug mode) every
//! statement in a wrapped function emits a `line` event with a
//! snapshot of the in-scope variables, then blocks reading one
//! host command line (`go`, or `set\t<var>\t<value>` lines
//! followed by `go`). The host below owns breakpoints
//! (function/line, conditional, ignore-count, enable/disable),
//! stepping (step/next/finish), watchpoints, frame inspection
//! and `set variable` on top of that event stream. The program
//! being debugged is a real compiled YEV binary executing real
//! code; only its stdin belongs to the debugger.
//!
//! `yevc trace` / `yevc profile` use the same instrumentation
//! without line events or waiting, so their output now carries
//! arguments and return values too.
//!
//! Boundaries (documented in docs/deepen8-debugger.md):
//! reference-returning and variadic free functions are
//! reported as skipped (closure27-e closed the generator,
//! generator-method and return-only-generic cases below).
//! Closure11: `set` also works on parameters (shadowed by
//! mutable copies in the instrumented body, since YEV
//! parameters are immutable) and on scalar/String fields
//! of mutable struct locals (`set p.x 5`), and statements
//! inside match arms, closures and expression-position
//! blocks get line events, so stepping enters them
//! (async closures are not instrumented: their body runs
//! on another thread and must not read the debugger's
//! stdin). Closure12: nested struct fields (`set p.q.x 5`,
//! depth-capped), closure parameters (same shadow-copy
//! trick), and DAP `setVariable` on top of the same
//! settable registry the REPL uses. Values render for scalars,
//! String, Char, List<scalar>, Option<scalar>, tuples of
//! renderable elements and structs one field level deep;
//! closure27-e renders generic/enum/class/container values
//! concretely through the `debug_render` builtin (decided at
//! monomorphization, depth-capped, `<Type>` only for handles
//! and other opaque values) rather than a fake `<T>`.
//! Closure15: the event stream is serialized across threads.
//! Every marker emission (and, in debug mode, the wait for the
//! host's `go`) runs under a token-channel lock spliced into
//! the instrumented program, so events from spawned threads
//! cannot interleave on a line or race reading the host
//! command channel; a paused thread holds the lock, so other
//! threads stop at their next event (all-threads-stopped at
//! event boundaries, as DAP reports). Closure27-e: every
//! event carries the OS thread id (`io_thread_id()`, gettid),
//! and the REPL/DAP/trace hosts keep per-thread stacks, so
//! frames, stepping depth and DAP thread ids are per-thread;
//! non-instrumented program output can still interleave with
//! markers. Remote
//! debugging is DAP over TCP on loopback only
//! (`yevc dap --listen 127.0.0.1:<port>`); device debugging
//! stays with the final phone stage. Closure16: generic
//! (type parameters inferable from parameters) and async
//! free functions wrap like plain ones (generic values
//! rendered as `<T>` until closure27-e); methods instrument
//! in place in debug
//! mode (enter + line events, no exit -- the host
//! reconciles its stack when the caller resumes, and a
//! recursive method's depth is its outer call's);
//! coverage instruments generic/async/reference-returning
//! bodies in place; match pattern bindings carry derived
//! types and scalar/String/struct bindings are `set`-able
//! through a shadow copy (the guard already ran on the
//! original). Closure17: trace/profile instrument
//! methods in place too -- enter event, then a deferred
//! exit event (defer runs on every return path, so
//! call counts and inclusive times are exact, recursive
//! methods included; the exit carried no return value
//! until closure27-e captured it at each return site).
//! Closure18: generic, async, reference-returning and
//! variadic methods instrument in place in debug and
//! trace/profile like plain methods (no wrapper, so no
//! calling convention to reproduce); generator methods
//! stayed skipped until closure27-e. Closure27-e: eager
//! generator methods/functions instrument like plain ones
//! and lazy ones instrument their producer under the
//! generator's name (the pause parks the producer while
//! the consumer blocks in `next()`, serialized by the
//! event lock); generic free functions whose type
//! parameter appears only in the return type wrap by
//! passing explicit type arguments to the original;
//! `set` reaches `self`/reference-parameter fields
//! (write-through for `&mut`, a shadow copy for owned
//! `self` and scalar/String reference parameters, whose
//! caller variable the language ABI cannot write through;
//! shared `&self`/`&param` fields stay unsettable); trace
//! method exits carry the rendered return value captured
//! at return/tail/`?` sites.

use crate::ast::*;
use crate::diag::Span;
use crate::{lexer, parser};
use std::collections::{HashMap, HashSet};
use std::io::{BufRead, Write};
use std::process::ExitCode;

pub const TRACE_MARKER: &str = "@@YEVTRACE@@";
pub const LINE_MARKER: &str = "@@YEVDBG@@";
pub const COV_MARKER: &str = "@@YEVCOV@@";

#[derive(Clone, Copy, PartialEq, Eq)]
pub enum Mode {
    Trace,
    Debug,
    /// Line coverage (closure10 stage 7): a marker before
    /// every statement of every wrapped free function, no
    /// waiting and no variable snapshots. `lines` is the
    /// coverable set; executed markers are the covered set.
    Coverage,
}

pub struct Instrumented {
    pub prog: Program,
    pub traced: Vec<String>,
    pub skipped: Vec<String>,
    /// (file index, function, line) for every statement that got
    /// a line event (debug mode), for breakpoint validation.
    pub lines: Vec<(usize, String, usize)>,
    /// Mutable scalar locals `set` can assign, keyed by
    /// (file index, function, line): (name, "int"|"float"|"bool"|"string").
    pub settable: HashMap<(usize, String, usize), Vec<(String, String)>>,
}

struct Ctx {
    prefix: String,
    mode: Mode,
    line_offset: usize,
    fns: HashMap<String, (Vec<TypeExpr>, TypeExpr, bool, bool)>, // params, ret, generic, async
    structs: HashMap<String, Vec<(String, TypeExpr)>>,
    /// Generic structs and enums (closure16): type
    /// parameters plus fields/variants, so a match pattern
    /// binding's type can be derived from the scrutinee
    /// type (snapshot rendering and `set` on the binding).
    generic_structs: HashMap<String, (Vec<String>, Vec<(String, TypeExpr)>)>,
    enums: HashMap<String, (Vec<String>, Vec<(String, Vec<TypeExpr>)>)>,
    /// Class names (including plain classes desugared to
    /// struct + impl): heap handles, never Copy, even though
    /// their fields join `structs` for rendering.
    classes: HashSet<String>,
    /// Method names declared with an owned `self` somewhere:
    /// calling one moves the receiver binding.
    owned_self_methods: HashSet<String>,
    lines: Vec<(usize, String, usize)>,
    settable: HashMap<(usize, String, usize), Vec<(String, String)>>,
    /// Type parameters of the function/method currently
    /// being instrumented (closure27-e): a value whose
    /// type mentions one renders through `debug_render`,
    /// which monomorphization resolves concretely.
    generic_params: HashSet<String>,
    /// Closure68-a: (owner, method) -> owned-self, so a
    /// method call that consumes its receiver marks the
    /// receiver binding moved for later snapshots.
    methods: HashMap<(String, String), bool>,
}

#[derive(Clone)]
struct VarInfo {
    name: String,
    ty: Option<TypeExpr>,
    mutable: bool,
    /// Assignment/render place when it differs from the
    /// display name (owned `self` shadow, closure27-e).
    place: Option<String>,
    /// The value was moved out of this binding by an
    /// earlier statement (tracked conservatively by
    /// `scan_moves_*` / `collect_moves_*` below, with
    /// branch, loop and match states merged), so a
    /// snapshot renders it as `<moved>` instead of
    /// borrowing it: borrowing a moved value is E201
    /// in the instrumented program even though the
    /// original checks. Moved bindings are also absent
    /// from the `set` list until reassigned.
    moved: bool,
}

fn named(name: &str, span: Span) -> TypeExpr {
    TypeExpr::Named(name.to_string(), span)
}

const INT_TYPES: [&str; 9] = [
    "Int", "Int8", "Int16", "Int32", "Byte", "UInt16", "UInt32", "UInt64", "Char",
];

fn is_scalar(ty: &TypeExpr) -> bool {
    matches!(ty, TypeExpr::Named(n, _) if INT_TYPES.contains(&n.as_str())
        || matches!(n.as_str(), "Float" | "Float32" | "Bool"))
}

/// Helper functions spliced into the instrumented program,
/// written in YEV and parsed with the real parser. `{p}` is the
/// collision-free prefix.
fn helper_source(p: &str) -> String {
    format!(
        r#"
fn {p}esc(s: &String) -> String {{
    // closure62-a: byte_at/byte_string, not slice(i, i + 1):
    // a snapshot of an Arabic (or binary) String local
    // trapped on the UTF-8 slice boundary check.
    var out = "";
    var i = 0;
    while i < s.len() {{
        let b = s.byte_at(i);
        if b == 10 {{ out += "\\n"; }}
        else if b == 9 {{ out += "\\t"; }}
        else if b == 13 {{ out += "\\r"; }}
        else if b == 92 {{ out += "\\\\"; }}
        else {{ out += byte_string(b); }}
        i = i + 1;
    }}
    return out;
}}
fn {p}list_int(xs: &List<Int>) -> String {{
    var out = "[";
    var i = 0;
    while i < xs.len() && i < 16 {{
        if i > 0 {{ out += ", "; }}
        out += to_string(xs[i]);
        i = i + 1;
    }}
    if xs.len() > 16 {{ out += ", ... len="; out += to_string(xs.len()); }}
    out += "]";
    return out;
}}
fn {p}list_float(xs: &List<Float>) -> String {{
    var out = "[";
    var i = 0;
    while i < xs.len() && i < 16 {{
        if i > 0 {{ out += ", "; }}
        out += to_string(xs[i]);
        i = i + 1;
    }}
    if xs.len() > 16 {{ out += ", ... len="; out += to_string(xs.len()); }}
    out += "]";
    return out;
}}
fn {p}list_bool(xs: &List<Bool>) -> String {{
    var out = "[";
    var i = 0;
    while i < xs.len() && i < 16 {{
        if i > 0 {{ out += ", "; }}
        out += to_string(xs[i]);
        i = i + 1;
    }}
    if xs.len() > 16 {{ out += ", ... len="; out += to_string(xs.len()); }}
    out += "]";
    return out;
}}
fn {p}list_string(xs: &List<String>) -> String {{
    var out = "[";
    var i = 0;
    while i < xs.len() && i < 16 {{
        if i > 0 {{ out += ", "; }}
        out += "\"";
        out += {p}esc(&xs[i]);
        out += "\"";
        i = i + 1;
    }}
    if xs.len() > 16 {{ out += ", ... len="; out += to_string(xs.len()); }}
    out += "]";
    return out;
}}
fn {p}opt_int(o: &Option<Int>) -> String {{
    match o {{ Some(v) => {{ return "Some(" + to_string(v) + ")"; }},
               None => {{ return "None"; }} }};
    return "?";
}}
fn {p}opt_float(o: &Option<Float>) -> String {{
    match o {{ Some(v) => {{ return "Some(" + to_string(v) + ")"; }},
               None => {{ return "None"; }} }};
    return "?";
}}
fn {p}opt_bool(o: &Option<Bool>) -> String {{
    match o {{ Some(v) => {{ return "Some(" + to_string(v) + ")"; }},
               None => {{ return "None"; }} }};
    return "?";
}}
fn {p}opt_string(o: &Option<String>) -> String {{
    match o {{ Some(_) => {{ return "Some(<String>)"; }},
               None => {{ return "None"; }} }};
    return "?";
}}
fn {p}parse_int(s: &String) -> Int {{
    var v = 0;
    var neg = false;
    var i = 0;
    if s.len() > 0 && s.byte_at(0) == 45 {{ neg = true; i = 1; }}
    while i < s.len() {{
        let d = s.byte_at(i);
        var digit = 0 - 1;
        if d >= 48 && d <= 57 {{ digit = d - 48; }}
        if digit < 0 {{ i = s.len(); }}
        else {{ v = v * 10 + digit; i = i + 1; }}
    }}
    if neg {{ return 0 - v; }}
    return v;
}}
fn {p}parse_float(s: &String) -> Float {{
    var v = 0.0;
    var neg = false;
    var i = 0;
    if s.len() > 0 && s.byte_at(0) == 45 {{ neg = true; i = 1; }}
    else if s.len() > 0 && s.byte_at(0) == 43 {{ i = 1; }}
    var seen_dot = false;
    var scale = 1.0;
    var exp = 0;
    var exp_neg = false;
    var in_exp = false;
    while i < s.len() {{
        let d = s.byte_at(i);
        if d == 46 && !seen_dot && !in_exp {{ seen_dot = true; i = i + 1; }}
        else if (d == 101 || d == 69) && !in_exp {{
            in_exp = true;
            i = i + 1;
            if i < s.len() && s.byte_at(i) == 45 {{ exp_neg = true; i = i + 1; }}
            else if i < s.len() && s.byte_at(i) == 43 {{ i = i + 1; }}
        }} else {{
            var digit = 0 - 1;
            if d >= 48 && d <= 57 {{ digit = d - 48; }}
            if digit < 0 {{ i = s.len(); }}
            else if in_exp {{ exp = exp * 10 + digit; i = i + 1; }}
            else if seen_dot {{
                scale = scale / 10.0;
                v = v + toFloat(digit) * scale;
                i = i + 1;
            }} else {{ v = v * 10.0 + toFloat(digit); i = i + 1; }}
        }}
    }}
    var factor = 1.0;
    var e = 0;
    while e < exp {{
        if exp_neg {{ factor = factor / 10.0; }}
        else {{ factor = factor * 10.0; }}
        e = e + 1;
    }}
    if neg {{ return 0.0 - v * factor; }}
    return v * factor;
}}
fn {p}is_set(reply: &String, name: &String) -> Bool {{
    var want = "set\t";
    want += name;
    want += "\t";
    return reply.starts_with(&want);
}}
fn {p}set_rest(reply: &String, name: &String) -> String {{
    // Only evaluated inside the {p}is_set branch, so the
    // bound sits just past "set\t" + name + "\t": a real
    // character boundary even for an Arabic name.
    return reply.slice(name.len() + 5, reply.len());
}}
struct {p}Gate {{ x: Int }}
companion {p}Gate {{
    static lock: Channel<Int> = {{ let ch: Channel<Int> = channel(1); ch.send(1); ch }};
}}
fn {p}lock() -> Unit {{
    match {p}Gate::lock.recv() {{
        Some(v) => {{ return; }},
        None => {{ return; }}
    }};
}}
fn {p}unlock() -> Unit {{
    {p}Gate::lock.send(1);
    return;
}}
"#
    )
}

fn parse_helpers(prefix: &str) -> Vec<Item> {
    let src = helper_source(prefix);
    let toks = lexer::lex(&src).expect("debugger helper source lexes");
    parser::Parser::new(toks)
        .parse_program()
        .expect("debugger helper source parses")
        .items
}

// ---------- expression builders ----------

fn expr(span: Span, kind: ExprKind) -> Expr {
    Expr { kind, span }
}
fn name_expr(span: Span, n: &str) -> Expr {
    expr(span, ExprKind::Name(n.to_string()))
}
fn str_expr(span: Span, s: String) -> Expr {
    expr(span, ExprKind::Str(s))
}
fn call(span: Span, f: &str, args: Vec<Expr>) -> Expr {
    expr(span, ExprKind::Call(Box::new(name_expr(span, f)), args))
}
fn ref_expr(span: Span, e: Expr) -> Expr {
    expr(span, ExprKind::Unary(UnOp::Ref, Box::new(e)))
}
fn concat(span: Span, parts: Vec<Expr>) -> Expr {
    let mut it = parts.into_iter();
    let mut acc = it.next().unwrap_or_else(|| str_expr(span, String::new()));
    for part in it {
        acc = expr(
            span,
            ExprKind::Binary(BinOp::Add, Box::new(acc), Box::new(part)),
        );
    }
    acc
}

/// Initializer for a mutable shadow copy of a parameter or
/// match binding. The renamed original may be a reference
/// (`name: &String` becomes `__param_name: &String` while the
/// shadow is `var name: String`), and YEV does not implicitly
/// clone a `&String` into a `String`, so a plain
/// `var name: String = __param_name;` is a type error in the
/// instrumented program. The settable scalar/String types
/// therefore copy through an identity operation, which the
/// checker accepts for both the owned and the referenced
/// form (`"" + x`, `x + 0`, `x + 0.0`, `x && true`); every
/// other type keeps the plain move of the renamed original.
fn shadow_copy_expr(span: Span, value: Expr, ty: &Option<TypeExpr>) -> Expr {
    let identity = |value: Expr, op: BinOp, other: Expr, flip: bool| {
        if flip {
            expr(span, ExprKind::Binary(op, Box::new(other), Box::new(value)))
        } else {
            expr(span, ExprKind::Binary(op, Box::new(value), Box::new(other)))
        }
    };
    match ty {
        Some(TypeExpr::Named(n, _)) if n == "String" => {
            identity(value, BinOp::Add, str_expr(span, String::new()), true)
        }
        Some(TypeExpr::Named(n, _)) if n == "Int" => {
            identity(value, BinOp::Add, expr(span, ExprKind::Int(0)), false)
        }
        Some(TypeExpr::Named(n, _)) if n == "Float" => {
            identity(value, BinOp::Add, expr(span, ExprKind::Float(0.0)), false)
        }
        Some(TypeExpr::Named(n, _)) if n == "Bool" => {
            identity(value, BinOp::And, expr(span, ExprKind::Bool(true)), false)
        }
        _ => value,
    }
}

/// Give every synthetic expression node a distinct
/// column on the same line. Marker/render expressions
/// are built with the enclosing function span for every
/// node; sharing that span across literals, calls and
/// field accesses corrupts a lazy-generator producer
/// frame (closure27-e), while the same code written in
/// source (distinct spans) runs correctly.
fn uniquify_type(ty: &mut TypeExpr, base: Span, next: &mut usize) {
    let span = Span::new(base.line, base.col + *next);
    *next += 1;
    match ty {
        TypeExpr::Named(_, s) => *s = span,
        TypeExpr::Option(inner, s) | TypeExpr::List(inner, s) => {
            *s = span;
            uniquify_type(inner, base, next);
        }
        TypeExpr::Result(a, b, s) => {
            *s = span;
            uniquify_type(a, base, next);
            uniquify_type(b, base, next);
        }
        TypeExpr::Tuple(elems, s) => {
            *s = span;
            for elem in elems {
                uniquify_type(elem, base, next);
            }
        }
        TypeExpr::Generic(_, args, s) => {
            *s = span;
            for arg in args {
                uniquify_type(arg, base, next);
            }
        }
        TypeExpr::Fn(params, ret, s) => {
            *s = span;
            for param in params {
                uniquify_type(param, base, next);
            }
            uniquify_type(ret, base, next);
        }
        TypeExpr::Ref(_, inner, s) => {
            *s = span;
            uniquify_type(inner, base, next);
        }
    }
}

fn uniquify_block(block: &mut Block, base: Span, next: &mut usize) {
    block.span = Span::new(base.line, base.col + *next);
    *next += 1;
    for stmt in &mut block.stmts {
        uniquify_stmt(stmt, base, next);
    }
    if let Some(tail) = &mut block.tail {
        uniquify_expr(tail, base, next);
    }
}

fn uniquify_stmt(stmt: &mut Stmt, base: Span, next: &mut usize) {
    let span = Span::new(base.line, base.col + *next);
    *next += 1;
    match stmt {
        Stmt::Let {
            span: s, ty, value, ..
        } => {
            *s = span;
            if let Some(ty) = ty {
                uniquify_type(ty, base, next);
            }
            uniquify_expr(value, base, next);
        }
        Stmt::Assign {
            place,
            value,
            span: s,
            ..
        } => {
            *s = span;
            uniquify_expr(place, base, next);
            uniquify_expr(value, base, next);
        }
        Stmt::Return(value, s) => {
            *s = span;
            if let Some(value) = value {
                uniquify_expr(value, base, next);
            }
        }
        Stmt::Break(_, s) | Stmt::Continue(_, s) => *s = span,
        Stmt::Expr(e) => uniquify_expr(e, base, next),
        Stmt::If {
            cond,
            then,
            els,
            span: s,
        } => {
            *s = span;
            uniquify_expr(cond, base, next);
            uniquify_block(then, base, next);
            if let Some(els) = els {
                match &mut **els {
                    StmtOrBlock::Block(b) => uniquify_block(b, base, next),
                    StmtOrBlock::If(stmt) => uniquify_stmt(stmt, base, next),
                }
            }
        }
        Stmt::While {
            cond,
            body,
            span: s,
            invariants,
            variant,
            ..
        } => {
            *s = span;
            uniquify_expr(cond, base, next);
            for invariant in invariants {
                uniquify_expr(invariant, base, next);
            }
            if let Some(variant) = variant {
                uniquify_expr(variant, base, next);
            }
            uniquify_block(body, base, next);
        }
        Stmt::For {
            span: s,
            from,
            to,
            body,
            invariants,
            variant,
            ..
        } => {
            *s = span;
            uniquify_expr(from, base, next);
            uniquify_expr(to, base, next);
            for invariant in invariants {
                uniquify_expr(invariant, base, next);
            }
            if let Some(variant) = variant {
                uniquify_expr(variant, base, next);
            }
            uniquify_block(body, base, next);
        }
        Stmt::ForEach {
            span: s,
            iter,
            body,
            invariants,
            variant,
            ..
        } => {
            *s = span;
            uniquify_expr(iter, base, next);
            for invariant in invariants {
                uniquify_expr(invariant, base, next);
            }
            if let Some(variant) = variant {
                uniquify_expr(variant, base, next);
            }
            uniquify_block(body, base, next);
        }
        Stmt::LetTuple { span: s, value, .. } => {
            *s = span;
            uniquify_expr(value, base, next);
        }
        _ => {}
    }
}

fn uniquify_expr(e: &mut Expr, base: Span, next: &mut usize) {
    e.span = Span::new(base.line, base.col + *next);
    *next += 1;
    match &mut e.kind {
        ExprKind::Unary(_, inner)
        | ExprKind::Field(inner, _)
        | ExprKind::Try(inner)
        | ExprKind::Await(inner)
        | ExprKind::Yield(inner)
        | ExprKind::YieldFrom(inner)
        | ExprKind::DeferExpr(inner)
        | ExprKind::NamedArg(_, inner)
        | ExprKind::Spread(inner) => uniquify_expr(inner, base, next),
        ExprKind::Binary(_, a, b)
        | ExprKind::Index(a, b)
        | ExprKind::Coalesce(a, b)
        | ExprKind::Pipeline(a, b) => {
            uniquify_expr(a, base, next);
            uniquify_expr(b, base, next);
        }
        ExprKind::Call(callee, args) => {
            uniquify_expr(callee, base, next);
            for arg in args {
                uniquify_expr(arg, base, next);
            }
        }
        ExprKind::StructLit(_, fields) => {
            for (_, value, fspan) in fields {
                *fspan = Span::new(base.line, base.col + *next);
                *next += 1;
                uniquify_expr(value, base, next);
            }
        }
        ExprKind::ListLit(elems) | ExprKind::TupleLit(elems) | ExprKind::SpreadList(elems) => {
            for elem in elems {
                uniquify_expr(elem, base, next);
            }
        }
        ExprKind::GenericCall(_, type_args, args) => {
            for ty in type_args {
                uniquify_type(ty, base, next);
            }
            for arg in args {
                uniquify_expr(arg, base, next);
            }
        }
        ExprKind::Lambda { params, ret, body } | ExprKind::AsyncLambda { params, ret, body } => {
            for (_, ty, pspan) in params {
                *pspan = Span::new(base.line, base.col + *next);
                *next += 1;
                if let Some(ty) = ty {
                    uniquify_type(ty, base, next);
                }
            }
            if let Some(ret) = ret {
                uniquify_type(ret, base, next);
            }
            uniquify_expr(body, base, next);
        }
        ExprKind::Defer(block) | ExprKind::Block(block) => uniquify_block(block, base, next),
        ExprKind::Guard { cond, els } => {
            uniquify_expr(cond, base, next);
            uniquify_block(els, base, next);
        }
        ExprKind::MacroCall(_, args) => {
            for arg in args {
                uniquify_expr(arg, base, next);
            }
        }
        ExprKind::SafeNav(inner, _, args) => {
            uniquify_expr(inner, base, next);
            if let Some(args) = args {
                for arg in args {
                    uniquify_expr(arg, base, next);
                }
            }
        }
        ExprKind::If(cond, then, els) => {
            uniquify_expr(cond, base, next);
            uniquify_block(then, base, next);
            uniquify_block(els, base, next);
        }
        ExprKind::Match(scrut, arms) | ExprKind::When(scrut, arms) => {
            uniquify_expr(scrut, base, next);
            for arm in arms {
                arm.span = Span::new(base.line, base.col + *next);
                *next += 1;
                if let Some(guard) = &mut arm.guard {
                    uniquify_expr(guard, base, next);
                }
                match &mut arm.body {
                    ArmBody::Expr(e) => uniquify_expr(e, base, next),
                    ArmBody::Block(b) => uniquify_block(b, base, next),
                }
            }
        }
        _ => {}
    }
}

/// Emit a marker line piecewise (`print` each part,
/// then a newline) under the event lock, with every
/// part first bound to a local. Binding first keeps
/// nested render/helper temporaries (e.g.
/// `esc(&to_string(self.field))`) alive in named
/// slots; evaluating them inline in the print calls
/// corrupts a lazy-generator producer frame
/// (closure27-e).
fn marker_parts_stmt(span: Span, parts: Vec<Expr>) -> Stmt {
    // Synthetic statements get distinct columns on the
    // same line: sharing the function span for every
    // synthetic local/call corrupts a lazy-generator
    // producer frame (closure27-e).
    let at = |offset: usize| Span::new(span.line, span.col + 1000 + offset);
    let mut stmts: Vec<Stmt> = Vec::new();
    let mut locals: Vec<String> = Vec::new();
    let mut next_span = 10000usize;
    for (i, mut part) in parts.into_iter().enumerate() {
        uniquify_expr(&mut part, span, &mut next_span);
        let name = format!("__yev_dbg_part_{}_{}_{i}", span.line, span.col);
        let local_span = at(i * 10);
        stmts.push(Stmt::Let {
            name: name.clone(),
            span: local_span,
            mutable: false,
            ty: Some(named("String", local_span)),
            value: part,
        });
        locals.push(name);
    }
    for (i, name) in locals.iter().enumerate() {
        let print_span = at(500 + i * 10);
        stmts.push(Stmt::Expr(call(
            print_span,
            "print",
            vec![name_expr(print_span, name)],
        )));
    }
    let newline_span = at(900);
    stmts.push(Stmt::Expr(call(
        newline_span,
        "println",
        vec![str_expr(newline_span, String::new())],
    )));
    let block_span = at(999);
    Stmt::Expr(expr(
        block_span,
        ExprKind::Block(Block {
            stmts,
            tail: None,
            span: block_span,
        }),
    ))
}

impl Ctx {
    /// Expression rendering `base` (of type `ty`) to a String.
    /// `base_is_ref` says `base` already has reference type, so
    /// helpers taking `&T` receive it directly. Rendering never
    /// moves the value: Strings/lists/options go through `&`.
    fn render(&self, span: Span, base: Expr, ty: &TypeExpr, base_is_ref: bool) -> Expr {
        let p = &self.prefix;
        // Closure27-e: generic-containing types render
        // concretely via debug_render (the concrete type is
        // known at monomorphization), escaped like every
        // other rendered value so tabs/newlines inside a
        // String field cannot break the marker protocol.
        let by_ref = |e: Expr| if base_is_ref { e } else { ref_expr(span, e) };
        if mentions_param(ty, &self.generic_params) {
            return call(
                span,
                &format!("{p}esc"),
                vec![ref_expr(
                    span,
                    call(span, "debug_render", vec![by_ref(base)]),
                )],
            );
        }
        match ty {
            TypeExpr::Ref(_, inner, _) => self.render(span, base, inner, true),
            TypeExpr::Named(n, _) if is_scalar(ty) => {
                let _ = n;
                call(
                    span,
                    &format!("{p}esc"),
                    vec![ref_expr(span, call(span, "to_string", vec![base]))],
                )
            }
            TypeExpr::Named(n, _) if n == "String" => concat(
                span,
                vec![
                    str_expr(span, "\"".into()),
                    call(span, &format!("{p}esc"), vec![by_ref(base)]),
                    str_expr(span, "\"".into()),
                ],
            ),
            TypeExpr::Named(n, _) if n == "Unit" => str_expr(span, "()".into()),
            TypeExpr::Named(n, _) => match self.structs.get(n) {
                Some(fields) => {
                    let mut parts = vec![str_expr(span, format!("{n}{{"))];
                    for (i, (fname, fty)) in fields.iter().enumerate() {
                        if i > 0 {
                            parts.push(str_expr(span, ", ".into()));
                        }
                        parts.push(str_expr(span, format!("{fname}=")));
                        let field =
                            expr(span, ExprKind::Field(Box::new(base.clone()), fname.clone()));
                        parts.push(self.render_field(span, field, fty));
                    }
                    parts.push(str_expr(span, "}".into()));
                    concat(span, parts)
                }
                // Enum/class/handle/other named types render
                // concretely through debug_render (handles
                // stay `<Type>` there, honestly opaque).
                None => call(
                    span,
                    &format!("{p}esc"),
                    vec![ref_expr(
                        span,
                        call(span, "debug_render", vec![by_ref(base)]),
                    )],
                ),
            },
            TypeExpr::List(elem, _) => {
                let helper = match &**elem {
                    TypeExpr::Named(n, _) if n == "Int" => Some("list_int"),
                    TypeExpr::Named(n, _) if n == "Float" => Some("list_float"),
                    TypeExpr::Named(n, _) if n == "Bool" => Some("list_bool"),
                    TypeExpr::Named(n, _) if n == "String" => Some("list_string"),
                    _ => None,
                };
                match helper {
                    Some(h) => call(span, &format!("{p}{h}"), vec![by_ref(base)]),
                    None => call(
                        span,
                        &format!("{p}esc"),
                        vec![ref_expr(
                            span,
                            call(span, "debug_render", vec![by_ref(base)]),
                        )],
                    ),
                }
            }
            TypeExpr::Option(elem, _) => {
                let helper = match &**elem {
                    TypeExpr::Named(n, _) if n == "Int" => Some("opt_int"),
                    TypeExpr::Named(n, _) if n == "Float" => Some("opt_float"),
                    TypeExpr::Named(n, _) if n == "Bool" => Some("opt_bool"),
                    TypeExpr::Named(n, _) if n == "String" => Some("opt_string"),
                    _ => None,
                };
                match helper {
                    Some(h) => call(span, &format!("{p}{h}"), vec![by_ref(base)]),
                    None => call(
                        span,
                        &format!("{p}esc"),
                        vec![ref_expr(
                            span,
                            call(span, "debug_render", vec![by_ref(base)]),
                        )],
                    ),
                }
            }
            TypeExpr::Tuple(elems, _) => {
                let mut parts = vec![str_expr(span, "(".into())];
                for (i, ety) in elems.iter().enumerate() {
                    if i > 0 {
                        parts.push(str_expr(span, ", ".into()));
                    }
                    let field = expr(span, ExprKind::Field(Box::new(base.clone()), i.to_string()));
                    parts.push(self.render_field(span, field, ety));
                }
                parts.push(str_expr(span, ")".into()));
                concat(span, parts)
            }
            // Result, generic instances (Box<Int>), fn types:
            // debug_render decides concretely at
            // monomorphization (fn/handle values stay
            // `<Type>` there).
            _ => call(
                span,
                &format!("{p}esc"),
                vec![ref_expr(
                    span,
                    call(span, "debug_render", vec![by_ref(base)]),
                )],
            ),
        }
    }

    /// Render a struct field / tuple element. Closure27-e:
    /// nested values render concretely too (debug_render
    /// borrows its argument and depth-caps, so no field is
    /// moved out and recursive types terminate).
    fn render_field(&self, span: Span, base: Expr, ty: &TypeExpr) -> Expr {
        self.render(span, base, ty, false)
    }

    fn render_var(&self, span: Span, var: &VarInfo) -> Expr {
        if var.moved {
            return str_expr(span, "<moved>".into());
        }
        match &var.ty {
            Some(ty) => self.render(
                span,
                name_expr(span, var.place.as_deref().unwrap_or(&var.name)),
                ty,
                false,
            ),
            None => str_expr(span, "?".into()),
        }
    }

    fn marker_parts_stmt(&self, span: Span, parts: Vec<Expr>) -> Stmt {
        marker_parts_stmt(span, parts)
    }

    /// `println("<marker>\t<kind>\t<fn>\t<line>\t<fileidx>\ttid=<os-thread-id>[\t<name>=<val>...]")`
    /// (closure27-e per-thread identity).
    #[allow(clippy::too_many_arguments)]
    fn marker_stmt(
        &self,
        span: Span,
        marker: &str,
        kind: &str,
        fn_name: &str,
        line: usize,
        file_idx: usize,
        vars: &[VarInfo],
    ) -> Stmt {
        let mut parts = vec![
            str_expr(
                span,
                format!("{marker}\t{kind}\t{fn_name}\t{line}\t{file_idx}\ttid="),
            ),
            call(
                span,
                "to_string",
                vec![call(span, "io_thread_id", Vec::new())],
            ),
        ];
        for var in vars {
            parts.push(str_expr(span, format!("\t{}=", var.name)));
            parts.push(self.render_var(span, var));
        }
        marker_parts_stmt(span, parts)
    }

    /// Event-stream lock (closure15): marker emission and the
    /// debug wait are atomic across threads. The lock is only
    /// held around the marker/wait pair, never across user
    /// code, so nested events cannot deadlock on it.
    fn lock_stmt(&self, span: Span) -> Stmt {
        let span = Span::new(span.line, span.col + 2000);
        Stmt::Expr(call(span, &format!("{}lock", self.prefix), Vec::new()))
    }
    fn unlock_stmt(&self, span: Span) -> Stmt {
        let span = Span::new(span.line, span.col + 2001);
        Stmt::Expr(call(span, &format!("{}unlock", self.prefix), Vec::new()))
    }

    /// Block reading host commands until `go` (or EOF, which
    /// `input()` reports as ""), applying any `set` commands to
    /// the mutable scalar locals in `settable`.
    fn wait_stmts(&self, span: Span, settable: &[VarInfo]) -> Vec<Stmt> {
        let p = &self.prefix;
        let reply = format!("{p}reply");
        let mut body: Vec<Stmt> = Vec::new();
        for var in settable {
            let Some(ty) = &var.ty else { continue };
            let TypeExpr::Named(tname, _) = ty else {
                continue;
            };
            let rest = call(
                span,
                &format!("{p}set_rest"),
                vec![
                    ref_expr(span, name_expr(span, &reply)),
                    ref_expr(span, str_expr(span, var.name.clone())),
                ],
            );
            let value = match tname.as_str() {
                "Int" => call(span, &format!("{p}parse_int"), vec![ref_expr(span, rest)]),
                "Float" => call(span, &format!("{p}parse_float"), vec![ref_expr(span, rest)]),
                "Bool" => expr(
                    span,
                    ExprKind::Binary(
                        BinOp::Eq,
                        Box::new(rest),
                        Box::new(str_expr(span, "true".into())),
                    ),
                ),
                "String" => rest,
                _ => continue,
            };
            body.push(Stmt::If {
                cond: call(
                    span,
                    &format!("{p}is_set"),
                    vec![
                        ref_expr(span, name_expr(span, &reply)),
                        ref_expr(span, str_expr(span, var.name.clone())),
                    ],
                ),
                then: Block {
                    stmts: vec![Stmt::Assign {
                        // `p.x` / `p.q.x` assigns the (nested)
                        // field; a plain name assigns the
                        // local/parameter.
                        place: {
                            let place_name = var.place.as_deref().unwrap_or(&var.name);
                            let mut parts = place_name.split('.');
                            let base = parts.next().unwrap_or(place_name);
                            let mut place = name_expr(span, base);
                            for field in parts {
                                place =
                                    expr(span, ExprKind::Field(Box::new(place), field.to_string()));
                            }
                            place
                        },
                        value,
                        span,
                        compound: None,
                    }],
                    tail: None,
                    span,
                },
                els: None,
                span,
            });
        }
        body.push(Stmt::Assign {
            place: name_expr(span, &reply),
            value: call(span, "input", Vec::new()),
            span,
            compound: None,
        });
        let cond = expr(
            span,
            ExprKind::Binary(
                BinOp::And,
                Box::new(expr(
                    span,
                    ExprKind::Binary(
                        BinOp::NotEq,
                        Box::new(name_expr(span, &reply)),
                        Box::new(str_expr(span, "go".into())),
                    ),
                )),
                Box::new(expr(
                    span,
                    ExprKind::Binary(
                        BinOp::NotEq,
                        Box::new(name_expr(span, &reply)),
                        Box::new(str_expr(span, String::new())),
                    ),
                )),
            ),
        );
        // Wrapped in `if true { ... }` for a fresh scope: YEV
        // rejects shadowing, and every line event declares its
        // own reply variable in the same enclosing block.
        let mut wait = vec![Stmt::If {
            cond: expr(span, ExprKind::Bool(true)),
            then: Block {
                stmts: vec![
                    Stmt::Let {
                        name: reply,
                        span,
                        mutable: true,
                        ty: Some(named("String", span)),
                        value: call(span, "input", Vec::new()),
                    },
                    Stmt::While {
                        is_loop: false,
                        invariants: Vec::new(),
                        variant: None,
                        cond,
                        body: Block {
                            stmts: body,
                            tail: None,
                            span,
                        },
                        span,
                        label: None,
                    },
                ],
                tail: None,
                span,
            },
            els: None,
            span,
        }];
        let mut next_span = 20000usize;
        for stmt in &mut wait {
            uniquify_stmt(stmt, span, &mut next_span);
        }
        wait
    }
}

// ---------- type inference for locals ----------

fn mentions_param(ty: &TypeExpr, params: &HashSet<String>) -> bool {
    match ty {
        TypeExpr::Named(n, _) => params.contains(n),
        TypeExpr::Option(t, _) | TypeExpr::List(t, _) | TypeExpr::Ref(_, t, _) => {
            mentions_param(t, params)
        }
        TypeExpr::Result(a, b, _) => mentions_param(a, params) || mentions_param(b, params),
        TypeExpr::Tuple(ts, _) => ts.iter().any(|t| mentions_param(t, params)),
        TypeExpr::Generic(_, args, _) => args.iter().any(|t| mentions_param(t, params)),
        TypeExpr::Fn(_, _, _) => false,
    }
}

impl Ctx {
    fn lookup<'a>(&self, scope: &'a [Vec<VarInfo>], name: &str) -> Option<&'a VarInfo> {
        scope
            .iter()
            .rev()
            .flat_map(|f| f.iter().rev())
            .find(|v| v.name == name)
    }

    fn infer(&self, e: &Expr, scope: &[Vec<VarInfo>]) -> Option<TypeExpr> {
        let span = e.span;
        match &e.kind {
            ExprKind::Int(_) => Some(named("Int", span)),
            ExprKind::Float(_) => Some(named("Float", span)),
            ExprKind::Num(v) => Some(named(v.type_name(), span)),
            ExprKind::Str(_) => Some(named("String", span)),
            ExprKind::Bool(_) => Some(named("Bool", span)),
            ExprKind::Name(n) => self.lookup(scope, n).and_then(|v| v.ty.clone()),
            ExprKind::Unary(UnOp::Neg | UnOp::BitNot, inner) => self.infer(inner, scope),
            ExprKind::Unary(UnOp::Not, _) => Some(named("Bool", span)),
            ExprKind::Unary(UnOp::Ref, inner) => self
                .infer(inner, scope)
                .map(|t| TypeExpr::Ref(false, Box::new(t), span)),
            ExprKind::Unary(UnOp::RefMut, inner) => self
                .infer(inner, scope)
                .map(|t| TypeExpr::Ref(true, Box::new(t), span)),
            ExprKind::Binary(op, a, b) => match op {
                BinOp::Eq
                | BinOp::NotEq
                | BinOp::Lt
                | BinOp::Le
                | BinOp::Gt
                | BinOp::Ge
                | BinOp::And
                | BinOp::Or => Some(named("Bool", span)),
                BinOp::Add => {
                    let ta = self.infer(a, scope);
                    if matches!(&ta, Some(TypeExpr::Named(n, _)) if n == "String") {
                        ta
                    } else {
                        ta.or_else(|| self.infer(b, scope))
                    }
                }
                _ => self.infer(a, scope).or_else(|| self.infer(b, scope)),
            },
            ExprKind::Call(callee, args) => match &callee.kind {
                ExprKind::Name(n) => {
                    if let Some((_, ret, generic, is_async)) = self.fns.get(n) {
                        if *generic {
                            return None;
                        }
                        // Closure68-a: calling an async fn
                        // yields Task<ret>, not ret; typing
                        // the local as ret made the snapshot
                        // render to_string(task) (E102 type
                        // mismatch in the instrumented
                        // program).
                        if *is_async {
                            return Some(TypeExpr::Generic(
                                "Task".to_string(),
                                vec![ret.clone()],
                                span,
                            ));
                        }
                        return Some(ret.clone());
                    }
                    match n.as_str() {
                        "to_string" | "debug_render" | "input" | "arg" | "char_string"
                        | "byte_string" => Some(named("String", span)),
                        "arg_count" | "time_ms" | "monotonic_ms" | "io_thread_id" | "toInt" => {
                            Some(named("Int", span))
                        }
                        "toFloat" => Some(named("Float", span)),
                        "println" | "print" | "eprintln" | "eprint" | "sleep_ms" => {
                            Some(named("Unit", span))
                        }
                        _ => None,
                    }
                }
                ExprKind::Qualified(parts) => {
                    let joined = parts.join("::");
                    match (joined.as_str(), args.first()) {
                        ("Option::Some", Some(a)) => self
                            .infer(a, scope)
                            .map(|t| TypeExpr::Option(Box::new(t), span)),
                        _ => None,
                    }
                }
                ExprKind::Field(_, method) if method == "len" => Some(named("Int", span)),
                _ => None,
            },
            ExprKind::GenericCall(n, _, _) => match self.fns.get(n) {
                Some((_, ret, false, false)) => Some(ret.clone()),
                Some((_, ret, false, true)) => Some(TypeExpr::Generic(
                    "Task".to_string(),
                    vec![ret.clone()],
                    span,
                )),
                _ => None,
            },
            ExprKind::Field(base, field) => {
                let bt = self.infer(base, scope)?;
                match bt {
                    TypeExpr::Named(n, _) => self
                        .structs
                        .get(&n)?
                        .iter()
                        .find(|(fname, _)| fname == field)
                        .map(|(_, t)| t.clone()),
                    TypeExpr::Ref(_, inner, _) => match *inner {
                        TypeExpr::Named(n, _) => self
                            .structs
                            .get(&n)?
                            .iter()
                            .find(|(fname, _)| fname == field)
                            .map(|(_, t)| t.clone()),
                        _ => None,
                    },
                    TypeExpr::Tuple(elems, _) => field
                        .parse::<usize>()
                        .ok()
                        .and_then(|i| elems.get(i).cloned()),
                    _ => None,
                }
            }
            ExprKind::Index(base, _) => match self.infer(base, scope)? {
                TypeExpr::List(elem, _) => Some(*elem),
                TypeExpr::Ref(_, inner, _) => match *inner {
                    TypeExpr::List(elem, _) => Some(*elem),
                    _ => None,
                },
                _ => None,
            },
            ExprKind::StructLit(n, _) => Some(named(n, span)),
            ExprKind::ListLit(elems) => elems
                .first()
                .and_then(|e| self.infer(e, scope))
                .map(|t| TypeExpr::List(Box::new(t), span)),
            ExprKind::TupleLit(elems) => {
                let mut ts = Vec::new();
                for e in elems {
                    ts.push(self.infer(e, scope)?);
                }
                Some(TypeExpr::Tuple(ts, span))
            }
            // Closure11: match/block/if values infer from
            // their tails so locals bound from them render
            // (and are settable) instead of showing `?`.
            ExprKind::Match(_, arms) => arms.iter().find_map(|arm| match &arm.body {
                ArmBody::Expr(body) => self.infer(body, scope),
                ArmBody::Block(block) => {
                    block.tail.as_ref().and_then(|tail| self.infer(tail, scope))
                }
            }),
            ExprKind::Block(block) => block.tail.as_ref().and_then(|tail| self.infer(tail, scope)),
            ExprKind::If(_, then, _) => then.tail.as_ref().and_then(|tail| self.infer(tail, scope)),
            ExprKind::Try(inner) => match self.infer(inner, scope)? {
                TypeExpr::Result(ok, _, _) => Some(*ok),
                TypeExpr::Option(t, _) => Some(*t),
                _ => None,
            },
            _ => None,
        }
    }
}

/// Substitute type parameters in `ty` from `map`
/// (closure16 pattern-binding types).
fn substitute_ty(ty: &TypeExpr, map: &HashMap<String, TypeExpr>) -> TypeExpr {
    match ty {
        TypeExpr::Named(n, _span) => map.get(n).cloned().unwrap_or_else(|| ty.clone()),
        TypeExpr::Option(inner, span) => {
            TypeExpr::Option(Box::new(substitute_ty(inner, map)), *span)
        }
        TypeExpr::Result(a, b, span) => TypeExpr::Result(
            Box::new(substitute_ty(a, map)),
            Box::new(substitute_ty(b, map)),
            *span,
        ),
        TypeExpr::List(inner, span) => TypeExpr::List(Box::new(substitute_ty(inner, map)), *span),
        TypeExpr::Tuple(elems, span) => {
            TypeExpr::Tuple(elems.iter().map(|t| substitute_ty(t, map)).collect(), *span)
        }
        TypeExpr::Generic(name, args, span) => TypeExpr::Generic(
            name.clone(),
            args.iter().map(|t| substitute_ty(t, map)).collect(),
            *span,
        ),
        TypeExpr::Fn(params, ret, span) => TypeExpr::Fn(
            params.iter().map(|t| substitute_ty(t, map)).collect(),
            Box::new(substitute_ty(ret, map)),
            *span,
        ),
        TypeExpr::Ref(mutable, inner, span) => {
            TypeExpr::Ref(*mutable, Box::new(substitute_ty(inner, map)), *span)
        }
    }
}

impl Ctx {
    /// Types of the names `pattern` binds, derived from
    /// the scrutinee type (closure16): variant payloads
    /// (Option/Result and declared enums, with generic
    /// substitution from the scrutinee's type arguments),
    /// tuple elements, struct fields, `@` bindings. An
    /// underivable binding keeps `None` (renders `?`, not
    /// settable) rather than a guessed type.
    fn pattern_binding_types(
        &self,
        pattern: &Pattern,
        scrut_ty: &Option<TypeExpr>,
    ) -> Vec<(String, Option<TypeExpr>)> {
        let mut out: Vec<(String, Option<TypeExpr>)> = Vec::new();
        self.collect_pattern_types(pattern, scrut_ty, &mut out);
        out
    }

    fn collect_pattern_types(
        &self,
        pattern: &Pattern,
        scrut_ty: &Option<TypeExpr>,
        out: &mut Vec<(String, Option<TypeExpr>)>,
    ) {
        match pattern {
            Pattern::Binding(name) => out.push((name.clone(), scrut_ty.clone())),
            Pattern::Variant(head, subs) => {
                let payloads = self.variant_payload_types(head, scrut_ty);
                for (index, sub) in subs.iter().enumerate() {
                    let payload_ty = payloads
                        .as_ref()
                        .and_then(|payloads| payloads.get(index).cloned());
                    self.collect_pattern_types(sub, &payload_ty, out);
                }
            }
            Pattern::Tuple(patterns) => {
                let elems = match scrut_ty {
                    Some(TypeExpr::Tuple(elems, _)) => Some(elems.clone()),
                    _ => None,
                };
                for (index, pattern) in patterns.iter().enumerate() {
                    let elem_ty = elems.as_ref().and_then(|elems| elems.get(index).cloned());
                    self.collect_pattern_types(pattern, &elem_ty, out);
                }
            }
            Pattern::Or(alts) => {
                // Every alternative binds the same names;
                // the first alternative's types stand.
                if let Some(first) = alts.first() {
                    self.collect_pattern_types(first, scrut_ty, out);
                }
            }
            Pattern::At(name, inner) => {
                out.push((name.clone(), scrut_ty.clone()));
                self.collect_pattern_types(inner, scrut_ty, out);
            }
            Pattern::Struct { name, fields, .. } => {
                let field_tys = self.struct_field_types(name, scrut_ty);
                for (field, sub) in fields {
                    let field_ty = field_tys.as_ref().and_then(|field_tys| {
                        field_tys
                            .iter()
                            .find(|(fname, _)| fname == field)
                            .map(|(_, ty)| ty.clone())
                    });
                    self.collect_pattern_types(sub, &field_ty, out);
                }
            }
            Pattern::Wildcard | Pattern::Literal(_) | Pattern::Range { .. } => {}
        }
    }

    /// Payload types of variant `head` when the scrutinee
    /// has type `scrut_ty`: `Some`/`Ok`/`Err` from
    /// Option/Result, otherwise the declared enum whose
    /// name matches the scrutinee type (falling back to a
    /// unique enum declaring the variant), with the
    /// scrutinee's type arguments substituted.
    fn variant_payload_types(
        &self,
        head: &str,
        scrut_ty: &Option<TypeExpr>,
    ) -> Option<Vec<TypeExpr>> {
        let variant = head.rsplit("::").next().unwrap_or(head);
        match (variant, scrut_ty) {
            ("Some", Some(TypeExpr::Option(inner, _))) => {
                return Some(vec![(**inner).clone()]);
            }
            ("Ok", Some(TypeExpr::Result(ok, _, _))) => {
                return Some(vec![(**ok).clone()]);
            }
            ("Err", Some(TypeExpr::Result(_, err, _))) => {
                return Some(vec![(**err).clone()]);
            }
            _ => {}
        }
        let (scrut_name, scrut_args): (Option<String>, Vec<TypeExpr>) = match scrut_ty {
            Some(TypeExpr::Named(name, _)) => (Some(name.clone()), Vec::new()),
            Some(TypeExpr::Generic(name, args, _)) => (Some(name.clone()), args.clone()),
            _ => (None, Vec::new()),
        };
        let mut found: Option<Vec<TypeExpr>> = None;
        for (enum_name, (type_params, variants)) in &self.enums {
            let Some((_, payload)) = variants.iter().find(|(name, _)| name == variant) else {
                continue;
            };
            let map: HashMap<String, TypeExpr> = type_params
                .iter()
                .cloned()
                .zip(scrut_args.iter().cloned())
                .collect();
            let payload: Vec<TypeExpr> = payload.iter().map(|ty| substitute_ty(ty, &map)).collect();
            if scrut_name.as_deref() == Some(enum_name.as_str()) {
                return Some(payload);
            }
            if found.is_some() {
                // Two enums declare this variant and the
                // scrutinee does not name either: unknown.
                return None;
            }
            found = Some(payload);
        }
        found
    }

    /// Field types of struct `name`, substituting the
    /// scrutinee's type arguments for a generic struct.
    fn struct_field_types(
        &self,
        name: &str,
        scrut_ty: &Option<TypeExpr>,
    ) -> Option<Vec<(String, TypeExpr)>> {
        if let Some(fields) = self.structs.get(name) {
            return Some(fields.clone());
        }
        let (type_params, fields) = self.generic_structs.get(name)?;
        let args: Vec<TypeExpr> = match scrut_ty {
            Some(TypeExpr::Generic(_, args, _)) => args.clone(),
            _ => Vec::new(),
        };
        let map: HashMap<String, TypeExpr> = type_params
            .iter()
            .cloned()
            .zip(args.iter().cloned())
            .collect();
        Some(
            fields
                .iter()
                .map(|(field, ty)| (field.clone(), substitute_ty(ty, &map)))
                .collect(),
        )
    }
}

// ---------- statement instrumentation ----------

// ---------- closure68-a: moved-binding tracking ----------
// A line snapshot renders every visible binding, and
// rendering borrows the binding. If an earlier statement
// moved the value out (let/assignment/call argument/
// return/match scrutinee/...), the instrumented program
// fails E201 (borrow of moved value) although the
// original checks -- the "debugger instrumentation type
// mismatch on a big app" defect: any app that moves a
// heap local and then executes another statement could
// not be debugged. The instrumentation therefore tracks
// moves conservatively and renders a moved binding as
// `<moved>` instead of borrowing it. Over-marking only
// hides a value in later snapshots; under-marking
// reintroduces the E201, so unknown call arguments are
// treated as moves and known borrow positions (field /
// index base, reference operand, binary operand, method
// receiver, `&param` argument) are not.

fn is_copy_ty(ty: &Option<TypeExpr>) -> bool {
    matches!(ty, Some(TypeExpr::Named(n, _)) if matches!(
        n.as_str(),
        "Int" | "Int8" | "Int16" | "Int32" | "Int64" | "Byte" | "UInt8"
            | "UInt16" | "UInt32" | "UInt64" | "Int128" | "UInt128"
            | "Float" | "Float16" | "Float32" | "Float64" | "Bool"
            | "Char" | "Unit"
    )) || matches!(ty, Some(TypeExpr::Ref(..)))
}

impl Ctx {
    /// Names whose value `e` moves out of their binding
    /// when evaluated in a move position (the whole
    /// expression's value is consumed).
    fn collect_moves_expr(&self, e: &Expr, scope: &[Vec<VarInfo>], out: &mut Vec<String>) {
        match &e.kind {
            ExprKind::Name(n) => out.push(n.clone()),
            ExprKind::Call(callee, args) => {
                match &callee.kind {
                    ExprKind::Name(n) => {
                        // Known free function: an argument
                        // moves only into an owned parameter.
                        // Builtins borrow. Anything else
                        // (closure value, unknown) is
                        // treated as owning.
                        let params = self.fns.get(n).map(|(p, _, _, _)| p.clone());
                        for (i, arg) in args.iter().enumerate() {
                            let borrows = match &params {
                                Some(params) => matches!(params.get(i), Some(TypeExpr::Ref(..))),
                                None => matches!(
                                    n.as_str(),
                                    "println"
                                        | "print"
                                        | "eprintln"
                                        | "eprint"
                                        | "to_string"
                                        | "debug_render"
                                        | "panic"
                                        | "exit"
                                        | "sleep_ms"
                                ),
                            };
                            if borrows {
                                self.collect_moves_borrow(arg, scope, out);
                            } else {
                                self.collect_moves_expr(arg, scope, out);
                            }
                        }
                    }
                    ExprKind::Field(base, method) => {
                        // Method receiver: borrowed unless
                        // the method takes owned self (or
                        // is Task::join, which consumes
                        // the task handle).
                        let receiver_ty = self.infer(base, scope);
                        let owner = match &receiver_ty {
                            Some(TypeExpr::Named(n, _)) => Some(owner_base(n)),
                            Some(TypeExpr::Generic(n, _, _)) => Some(owner_base(n)),
                            Some(TypeExpr::Ref(_, inner, _)) => match &**inner {
                                TypeExpr::Named(n, _) => Some(owner_base(n)),
                                TypeExpr::Generic(n, _, _) => Some(owner_base(n)),
                                _ => None,
                            },
                            _ => None,
                        };
                        let consumes = method == "join" && owner.as_deref() == Some("Task")
                            || owner.as_ref().is_some_and(|owner| {
                                self.methods
                                    .get(&(owner.clone(), method.clone()))
                                    .copied()
                                    .unwrap_or(false)
                            });
                        if consumes {
                            self.collect_moves_expr(base, scope, out);
                        } else {
                            self.collect_moves_borrow(base, scope, out);
                        }
                        for arg in args {
                            self.collect_moves_expr(arg, scope, out);
                        }
                    }
                    _ => {
                        self.collect_moves_borrow(callee, scope, out);
                        for arg in args {
                            self.collect_moves_expr(arg, scope, out);
                        }
                    }
                }
            }
            ExprKind::GenericCall(n, _, args) => {
                let params = self.fns.get(n).map(|(p, _, _, _)| p.clone());
                for (i, arg) in args.iter().enumerate() {
                    let borrows = match &params {
                        Some(params) => {
                            matches!(params.get(i), Some(TypeExpr::Ref(..)))
                        }
                        None => false,
                    };
                    if borrows {
                        self.collect_moves_borrow(arg, scope, out);
                    } else {
                        self.collect_moves_expr(arg, scope, out);
                    }
                }
            }
            ExprKind::StructLit(_, fields) => {
                for (_, value, _) in fields {
                    self.collect_moves_expr(value, scope, out);
                }
            }
            ExprKind::ListLit(items) | ExprKind::TupleLit(items) => {
                for item in items {
                    self.collect_moves_expr(item, scope, out);
                }
            }
            ExprKind::Match(scrut, arms) => {
                self.collect_moves_expr(scrut, scope, out);
                for arm in arms {
                    if let Some(guard) = &arm.guard {
                        self.collect_moves_borrow(guard, scope, out);
                    }
                    match &arm.body {
                        ArmBody::Expr(body) => self.collect_moves_expr(body, scope, out),
                        ArmBody::Block(block) => self.collect_moves_block(block, scope, out),
                    }
                }
            }
            ExprKind::Block(block) => self.collect_moves_block(block, scope, out),
            ExprKind::If(cond, then, els) => {
                self.collect_moves_borrow(cond, scope, out);
                self.collect_moves_block(then, scope, out);
                self.collect_moves_block(els, scope, out);
            }
            ExprKind::Try(inner) | ExprKind::Await(inner) => {
                self.collect_moves_expr(inner, scope, out)
            }
            ExprKind::Unary(UnOp::Ref | UnOp::RefMut, inner) => {
                self.collect_moves_borrow(inner, scope, out)
            }
            ExprKind::Binary(_, a, b) => {
                self.collect_moves_borrow(a, scope, out);
                self.collect_moves_borrow(b, scope, out);
            }
            ExprKind::Field(base, _) => self.collect_moves_borrow(base, scope, out),
            ExprKind::Index(base, index) => {
                self.collect_moves_borrow(base, scope, out);
                self.collect_moves_borrow(index, scope, out);
            }
            // Closures capture by reference for snapshot
            // purposes; their bodies run later (or never),
            // so moves inside them do not move the outer
            // binding at creation.
            _ => {}
        }
    }

    /// Moves inside an expression evaluated in a borrow
    /// position: the value itself is not consumed, but
    /// nested calls/blocks can still move other bindings.
    fn collect_moves_borrow(&self, e: &Expr, scope: &[Vec<VarInfo>], out: &mut Vec<String>) {
        match &e.kind {
            ExprKind::Name(_) => {}
            ExprKind::Call(..)
            | ExprKind::GenericCall(..)
            | ExprKind::Match(..)
            | ExprKind::Block(_)
            | ExprKind::If(..)
            | ExprKind::Try(_)
            | ExprKind::Await(_) => self.collect_moves_expr(e, scope, out),
            ExprKind::Binary(_, a, b) => {
                self.collect_moves_borrow(a, scope, out);
                self.collect_moves_borrow(b, scope, out);
            }
            ExprKind::Unary(_, inner) => self.collect_moves_borrow(inner, scope, out),
            ExprKind::Field(base, _) => self.collect_moves_borrow(base, scope, out),
            ExprKind::Index(base, index) => {
                self.collect_moves_borrow(base, scope, out);
                self.collect_moves_borrow(index, scope, out);
            }
            ExprKind::StructLit(_, fields) => {
                for (_, value, _) in fields {
                    self.collect_moves_expr(value, scope, out);
                }
            }
            ExprKind::ListLit(items) | ExprKind::TupleLit(items) => {
                for item in items {
                    self.collect_moves_expr(item, scope, out);
                }
            }
            _ => {}
        }
    }

    fn collect_moves_block(&self, block: &Block, scope: &[Vec<VarInfo>], out: &mut Vec<String>) {
        for stmt in &block.stmts {
            self.collect_moves_stmt(stmt, scope, out);
        }
        if let Some(tail) = &block.tail {
            self.collect_moves_expr(tail, scope, out);
        }
    }

    fn collect_moves_stmt(&self, stmt: &Stmt, scope: &[Vec<VarInfo>], out: &mut Vec<String>) {
        match stmt {
            Stmt::Let { value, .. }
            | Stmt::LetTuple { value, .. }
            | Stmt::LetPattern { value, .. } => self.collect_moves_expr(value, scope, out),
            Stmt::Assign { place, value, .. } => {
                self.collect_moves_borrow(place, scope, out);
                self.collect_moves_expr(value, scope, out);
            }
            Stmt::Return(Some(value), _) => {
                self.collect_moves_expr(value, scope, out);
            }
            Stmt::Return(None, _) => {}
            Stmt::Expr(e) => self.collect_moves_borrow(e, scope, out),
            Stmt::If {
                cond, then, els, ..
            } => {
                self.collect_moves_borrow(cond, scope, out);
                self.collect_moves_block(then, scope, out);
                if let Some(els) = els {
                    match &**els {
                        StmtOrBlock::Block(block) => self.collect_moves_block(block, scope, out),
                        StmtOrBlock::If(inner) => self.collect_moves_stmt(inner, scope, out),
                    }
                }
            }
            Stmt::While { cond, body, .. } => {
                self.collect_moves_borrow(cond, scope, out);
                self.collect_moves_block(body, scope, out);
            }
            Stmt::For { from, to, body, .. } => {
                self.collect_moves_borrow(from, scope, out);
                self.collect_moves_borrow(to, scope, out);
                self.collect_moves_block(body, scope, out);
            }
            Stmt::ForEach { iter, body, .. } => {
                self.collect_moves_expr(iter, scope, out);
                self.collect_moves_block(body, scope, out);
            }
            Stmt::GuardLet { value, els, .. } => {
                self.collect_moves_expr(value, scope, out);
                self.collect_moves_block(els, scope, out);
            }
            Stmt::IfLet {
                segs, then, els, ..
            } => {
                for segment in segs {
                    if let LetChainSeg::Pattern(_, value, _) = segment {
                        self.collect_moves_expr(value, scope, out);
                    }
                }
                self.collect_moves_block(then, scope, out);
                if let Some(els) = els {
                    match &**els {
                        StmtOrBlock::Block(block) => self.collect_moves_block(block, scope, out),
                        StmtOrBlock::If(inner) => self.collect_moves_stmt(inner, scope, out),
                    }
                }
            }
            Stmt::WhileLet { segs, body, .. } => {
                for segment in segs {
                    if let LetChainSeg::Pattern(_, value, _) = segment {
                        self.collect_moves_expr(value, scope, out);
                    }
                }
                self.collect_moves_block(body, scope, out);
            }
            _ => {}
        }
    }

    /// Mark every binding `stmt` moves out of as moved
    /// (innermost binding of each name, Copy types
    /// exempt). An assignment to a plain name
    /// re-initializes it, clearing the mark.
    fn apply_stmt_moves(&self, stmt: &Stmt, scope: &mut [Vec<VarInfo>]) {
        let mut moved = Vec::new();
        self.collect_moves_stmt(stmt, scope, &mut moved);
        for name in &moved {
            for frame in scope.iter_mut().rev() {
                if let Some(var) = frame.iter_mut().rev().find(|v| &v.name == name) {
                    if !is_copy_ty(&var.ty) {
                        var.moved = true;
                    }
                    break;
                }
            }
        }
        if let Stmt::Assign {
            place,
            compound: None,
            ..
        } = stmt
        {
            if let ExprKind::Name(name) = &place.kind {
                for frame in scope.iter_mut().rev() {
                    if let Some(var) = frame.iter_mut().rev().find(|v| &v.name == name) {
                        var.moved = false;
                        break;
                    }
                }
            }
        }
    }

    /// Mark bindings moved by evaluating `e` (a match
    /// scrutinee, loop iterable/condition) for the
    /// duration of an arm/body instrumentation; returns
    /// the saved flags for `restore_moved`.
    fn mark_expr_moves(&self, e: &Expr, scope: &mut [Vec<VarInfo>]) -> Vec<Vec<bool>> {
        let saved: Vec<Vec<bool>> = scope
            .iter()
            .map(|frame| frame.iter().map(|v| v.moved).collect())
            .collect();
        let mut moved = Vec::new();
        self.collect_moves_expr(e, scope, &mut moved);
        for name in &moved {
            for frame in scope.iter_mut().rev() {
                if let Some(var) = frame.iter_mut().rev().find(|v| &v.name == name) {
                    if !is_copy_ty(&var.ty) {
                        var.moved = true;
                    }
                    break;
                }
            }
        }
        saved
    }
}

fn visible_vars(scope: &[Vec<VarInfo>]) -> Vec<VarInfo> {
    let mut seen: HashSet<String> = HashSet::new();
    let mut out: Vec<VarInfo> = Vec::new();
    // Innermost binding wins; keep declaration order of the
    // winning bindings by walking outermost-first afterwards.
    let mut winners: HashMap<String, VarInfo> = HashMap::new();
    for frame in scope {
        for var in frame {
            winners.insert(var.name.clone(), var.clone());
        }
    }
    for frame in scope {
        for var in frame {
            if seen.insert(var.name.clone()) {
                if let Some(w) = winners.get(&var.name) {
                    // A moved binding renders as `<moved>`
                    // (closure68-a) and is excluded from the
                    // `set` list by settable_vars; rendering
                    // the value itself would be a use of a
                    // moved value in the instrumented program.
                    out.push(w.clone());
                }
            }
        }
    }
    out
}

fn is_settable_ty(ty: &Option<TypeExpr>) -> bool {
    matches!(ty, Some(TypeExpr::Named(n, _))
        if matches!(n.as_str(), "Int" | "Float" | "Bool" | "String"))
}

// ---------- moved-binding tracking ----------
//
// The line snapshot renders every visible binding, so it
// must know which bindings the original program has already
// moved at that point: rendering one is a use/borrow of a
// moved value and the whole instrumented program fails to
// check (this is what broke `yevc debug` on any program that
// moves a String/struct into a container and then executes
// another statement). The scan below mirrors the checker's
// ownership rules conservatively: a binding it cannot prove
// alive is treated as moved and omitted from the snapshot
// (and from `set`) until reassigned. Over-marking only hides
// a local; under-marking would break compilation, so every
// doubtful position counts as a move. This changes nothing
// in the checker: ordinary code keeps full ownership checks.

fn snapshot_moved(scope: &[Vec<VarInfo>]) -> Vec<Vec<bool>> {
    scope
        .iter()
        .map(|frame| frame.iter().map(|v| v.moved).collect())
        .collect()
}

fn restore_moved(scope: &mut [Vec<VarInfo>], snap: &[Vec<bool>]) {
    for (frame, saved) in scope.iter_mut().zip(snap.iter()) {
        for (var, moved) in frame.iter_mut().zip(saved.iter()) {
            var.moved = *moved;
        }
    }
}

/// Merge two branch-end states into `scope`: moved on either
/// path counts as moved, matching the checker's branch merge.
fn merge_moved(scope: &mut [Vec<VarInfo>], a: &[Vec<bool>], b: &[Vec<bool>]) {
    for (i, frame) in scope.iter_mut().enumerate() {
        for (j, var) in frame.iter_mut().enumerate() {
            let ma = a.get(i).and_then(|f| f.get(j)).copied().unwrap_or(var.moved);
            let mb = b.get(i).and_then(|f| f.get(j)).copied().unwrap_or(var.moved);
            var.moved = ma || mb;
        }
    }
}

/// Root binding name of a place expression (`a.b[0].c` -> `a`).
fn place_root(e: &Expr) -> Option<&str> {
    match &e.kind {
        ExprKind::Name(n) => Some(n),
        ExprKind::Field(base, _) | ExprKind::Index(base, _) => place_root(base),
        _ => None,
    }
}

/// Every name read in `e` (for closure captures), plus every
/// name bound inside it, so captures can be told apart from
/// closure-local bindings.
fn collect_names_expr(e: &Expr, reads: &mut Vec<String>, bound: &mut Vec<String>) {
    match &e.kind {
        ExprKind::Name(n) => reads.push(n.clone()),
        ExprKind::Unary(_, inner)
        | ExprKind::Field(inner, _)
        | ExprKind::Try(inner)
        | ExprKind::Await(inner)
        | ExprKind::Yield(inner)
        | ExprKind::YieldFrom(inner)
        | ExprKind::DeferExpr(inner)
        | ExprKind::NamedArg(_, inner)
        | ExprKind::Spread(inner) => collect_names_expr(inner, reads, bound),
        ExprKind::Binary(_, a, b)
        | ExprKind::Index(a, b)
        | ExprKind::Coalesce(a, b)
        | ExprKind::Pipeline(a, b) => {
            collect_names_expr(a, reads, bound);
            collect_names_expr(b, reads, bound);
        }
        ExprKind::Call(callee, args) => {
            collect_names_expr(callee, reads, bound);
            for arg in args {
                collect_names_expr(arg, reads, bound);
            }
        }
        ExprKind::GenericCall(_, _, args) | ExprKind::MacroCall(_, args) => {
            for arg in args {
                collect_names_expr(arg, reads, bound);
            }
        }
        ExprKind::StructLit(_, fields) => {
            for (_, value, _) in fields {
                collect_names_expr(value, reads, bound);
            }
        }
        ExprKind::ListLit(items) | ExprKind::TupleLit(items) | ExprKind::SpreadList(items) => {
            for item in items {
                collect_names_expr(item, reads, bound);
            }
        }
        ExprKind::Lambda { params, body, .. } | ExprKind::AsyncLambda { params, body, .. } => {
            for (name, _, _) in params {
                bound.push(name.clone());
            }
            collect_names_expr(body, reads, bound);
        }
        ExprKind::Defer(block) | ExprKind::Block(block) => {
            collect_names_block(block, reads, bound)
        }
        ExprKind::Guard { cond, els } => {
            collect_names_expr(cond, reads, bound);
            collect_names_block(els, reads, bound);
        }
        ExprKind::Match(scrut, arms) | ExprKind::When(scrut, arms) => {
            collect_names_expr(scrut, reads, bound);
            for arm in arms {
                bound.extend(arm.pattern.binding_names());
                if let Some(guard) = &arm.guard {
                    collect_names_expr(guard, reads, bound);
                }
                match &arm.body {
                    ArmBody::Expr(body) => collect_names_expr(body, reads, bound),
                    ArmBody::Block(block) => collect_names_block(block, reads, bound),
                }
            }
        }
        ExprKind::If(cond, then, els) => {
            collect_names_expr(cond, reads, bound);
            collect_names_block(then, reads, bound);
            collect_names_block(els, reads, bound);
        }
        ExprKind::SafeNav(inner, _, args) => {
            collect_names_expr(inner, reads, bound);
            if let Some(args) = args {
                for arg in args {
                    collect_names_expr(arg, reads, bound);
                }
            }
        }
        ExprKind::Interp(segs) => {
            for seg in segs {
                if let InterpSeg::Expr(inner) = seg {
                    collect_names_expr(inner, reads, bound);
                }
            }
        }
        _ => {}
    }
}

fn collect_names_block(block: &Block, reads: &mut Vec<String>, bound: &mut Vec<String>) {
    for stmt in &block.stmts {
        collect_names_stmt(stmt, reads, bound);
    }
    if let Some(tail) = &block.tail {
        collect_names_expr(tail, reads, bound);
    }
}

fn collect_names_stmt(stmt: &Stmt, reads: &mut Vec<String>, bound: &mut Vec<String>) {
    match stmt {
        Stmt::Let { name, value, .. } => {
            bound.push(name.clone());
            collect_names_expr(value, reads, bound);
        }
        Stmt::LetTuple { names, value, .. } => {
            bound.extend(names.iter().cloned());
            collect_names_expr(value, reads, bound);
        }
        Stmt::Assign { place, value, .. } => {
            collect_names_expr(place, reads, bound);
            collect_names_expr(value, reads, bound);
        }
        Stmt::Return(value, _) => {
            if let Some(value) = value {
                collect_names_expr(value, reads, bound);
            }
        }
        Stmt::If { cond, then, els, .. } => {
            collect_names_expr(cond, reads, bound);
            collect_names_block(then, reads, bound);
            if let Some(els) = els {
                match &**els {
                    StmtOrBlock::Block(block) => collect_names_block(block, reads, bound),
                    StmtOrBlock::If(inner) => collect_names_stmt(inner, reads, bound),
                }
            }
        }
        Stmt::While { cond, body, .. } => {
            collect_names_expr(cond, reads, bound);
            collect_names_block(body, reads, bound);
        }
        Stmt::For {
            name, from, to, body, ..
        } => {
            bound.push(name.clone());
            collect_names_expr(from, reads, bound);
            collect_names_expr(to, reads, bound);
            collect_names_block(body, reads, bound);
        }
        Stmt::ForEach {
            name,
            pattern,
            iter,
            body,
            ..
        } => {
            bound.push(name.clone());
            if let Some(pattern) = pattern {
                bound.extend(pattern.binding_names());
            }
            collect_names_expr(iter, reads, bound);
            collect_names_block(body, reads, bound);
        }
        Stmt::Expr(e) => collect_names_expr(e, reads, bound),
        _ => {}
    }
}

impl Ctx {
    /// Copy types, mirroring the checker: scalars, shared
    /// references, and aggregates of Copy fields/payloads.
    /// Anything unprovable (String, List, class, generic,
    /// unknown named) is non-Copy.
    fn is_copy_ty(&self, ty: &TypeExpr, seen: &mut HashSet<String>) -> bool {
        match ty {
            TypeExpr::Named(n, _) => {
                if is_scalar(ty) || matches!(n.as_str(), "Unit" | "Float16") {
                    return true;
                }
                // Classes are heap handles; a recursive type
                // is treated as non-Copy (conservative).
                if self.classes.contains(n) || !seen.insert(n.clone()) {
                    return false;
                }
                if let Some(fields) = self.structs.get(n) {
                    return fields.iter().all(|(_, t)| self.is_copy_ty(t, seen));
                }
                if let Some((_, variants)) = self.enums.get(n) {
                    return variants
                        .iter()
                        .all(|(_, ts)| ts.iter().all(|t| self.is_copy_ty(t, seen)));
                }
                false
            }
            TypeExpr::Ref(false, _, _) => true,
            TypeExpr::Ref(true, _, _) => false,
            TypeExpr::Option(inner, _) => self.is_copy_ty(inner, seen),
            TypeExpr::Result(a, b, _) => {
                self.is_copy_ty(a, seen) && self.is_copy_ty(b, seen)
            }
            TypeExpr::Tuple(elems, _) => elems.iter().all(|t| self.is_copy_ty(t, seen)),
            _ => false,
        }
    }

    /// Mark the innermost binding `name` moved if its type is
    /// known non-Copy. Unknown-typed bindings render as `?`
    /// without touching the value, so they need no marking.
    fn mark_moved(&self, scope: &mut [Vec<VarInfo>], name: &str) {
        for frame in scope.iter_mut().rev() {
            for var in frame.iter_mut().rev() {
                if var.name == name {
                    if let Some(ty) = &var.ty {
                        if !self.is_copy_ty(ty, &mut HashSet::new()) {
                            var.moved = true;
                        }
                    }
                    return;
                }
            }
        }
    }

    fn mark_revived(&self, scope: &mut [Vec<VarInfo>], name: &str) {
        for frame in scope.iter_mut().rev() {
            for var in frame.iter_mut().rev() {
                if var.name == name {
                    var.moved = false;
                    return;
                }
            }
        }
    }

    /// Scan an expression evaluated in a by-value position:
    /// non-Copy bindings it consumes are marked moved.
    fn scan_moves_expr(&self, e: &Expr, scope: &mut Vec<Vec<VarInfo>>) {
        match &e.kind {
            ExprKind::Name(n) => self.mark_moved(scope, n),
            // Borrows and borrowed operands do not move their
            // root; subexpressions that are not places still
            // evaluate (and can move) normally.
            ExprKind::Unary(_, inner) => self.scan_moves_borrowed(inner, scope),
            ExprKind::Binary(_, a, b) => {
                self.scan_moves_borrowed(a, scope);
                self.scan_moves_borrowed(b, scope);
            }
            ExprKind::Field(base, _) => {
                // Extracting a non-Copy field by value moves
                // the root binding; a Copy field does not.
                let field_ty = self.infer(e, scope);
                if let (Some(root), Some(ty)) = (place_root(e), field_ty) {
                    let root_is_ref = self
                        .lookup(scope, root)
                        .and_then(|v| v.ty.clone())
                        .is_some_and(|t| matches!(t, TypeExpr::Ref(_, _, _)));
                    if !root_is_ref && !self.is_copy_ty(&ty, &mut HashSet::new()) {
                        let root = root.to_string();
                        self.mark_moved(scope, &root);
                    }
                }
                self.scan_moves_borrowed(base, scope);
            }
            // Indexing clones/copies the element out; the
            // container binding stays alive.
            ExprKind::Index(base, index) => {
                self.scan_moves_borrowed(base, scope);
                self.scan_moves_expr(index, scope);
            }
            ExprKind::Call(callee, args) => self.scan_moves_call(callee, args, scope),
            ExprKind::GenericCall(name, _, args) => {
                self.scan_moves_named_call(name, args, scope)
            }
            ExprKind::StructLit(_, fields) => {
                for (_, value, _) in fields {
                    self.scan_moves_expr(value, scope);
                }
            }
            ExprKind::ListLit(items) | ExprKind::TupleLit(items) | ExprKind::SpreadList(items) => {
                for item in items {
                    self.scan_moves_expr(item, scope);
                }
            }
            ExprKind::Try(inner)
            | ExprKind::Await(inner)
            | ExprKind::Yield(inner)
            | ExprKind::YieldFrom(inner)
            | ExprKind::NamedArg(_, inner)
            | ExprKind::Spread(inner) => self.scan_moves_expr(inner, scope),
            ExprKind::Lambda { params, body, .. }
            | ExprKind::AsyncLambda { params, body, .. } => {
                // Creating a closure moves its non-Copy
                // captures out of the enclosing scope.
                let mut reads = Vec::new();
                let mut bound: Vec<String> = params.iter().map(|(n, _, _)| n.clone()).collect();
                collect_names_expr(body, &mut reads, &mut bound);
                // Mark every read that resolves to an outer
                // binding, even if the body also binds the
                // same name later: over-marking only hides a
                // local, under-marking breaks compilation.
                for name in reads {
                    self.mark_moved(scope, &name);
                }
            }
            ExprKind::Match(scrut, arms) | ExprKind::When(scrut, arms) => {
                self.scan_moves_expr(scrut, scope);
                let before = snapshot_moved(scope);
                let mut merged: Option<Vec<Vec<bool>>> = None;
                for arm in arms {
                    restore_moved(scope, &before);
                    if let Some(guard) = &arm.guard {
                        self.scan_moves_expr(guard, scope);
                    }
                    match &arm.body {
                        ArmBody::Expr(body) => self.scan_moves_expr(body, scope),
                        ArmBody::Block(block) => self.scan_moves_block(block, scope),
                    }
                    let end = snapshot_moved(scope);
                    merged = Some(match merged {
                        None => end,
                        Some(prev) => {
                            let mut probe = scope.clone();
                            merge_moved(&mut probe, &prev, &end);
                            snapshot_moved(&probe)
                        }
                    });
                }
                if let Some(merged) = merged {
                    restore_moved(scope, &merged);
                }
            }
            ExprKind::If(cond, then, els) => {
                self.scan_moves_expr(cond, scope);
                let before = snapshot_moved(scope);
                self.scan_moves_block(then, scope);
                let then_end = snapshot_moved(scope);
                restore_moved(scope, &before);
                self.scan_moves_block(els, scope);
                let else_end = snapshot_moved(scope);
                merge_moved(scope, &then_end, &else_end);
            }
            ExprKind::Block(block) => self.scan_moves_block(block, scope),
            ExprKind::Guard { cond, els } => {
                self.scan_moves_expr(cond, scope);
                // The else block diverges; its moves do not
                // reach the code after the guard.
                let before = snapshot_moved(scope);
                self.scan_moves_block(els, scope);
                restore_moved(scope, &before);
            }
            ExprKind::Coalesce(a, b) => {
                self.scan_moves_expr(a, scope);
                self.scan_moves_expr(b, scope);
            }
            ExprKind::SafeNav(inner, _, args) => {
                self.scan_moves_borrowed(inner, scope);
                if let Some(args) = args {
                    for arg in args {
                        self.scan_moves_expr(arg, scope);
                    }
                }
            }
            ExprKind::Interp(segs) => {
                for seg in segs {
                    if let InterpSeg::Expr(inner) = seg {
                        self.scan_moves_borrowed(inner, scope);
                    }
                }
            }
            ExprKind::MacroCall(_, args) => {
                for arg in args {
                    self.scan_moves_expr(arg, scope);
                }
            }
            // A defer runs at scope exit; its uses do not move
            // bindings for the statements in between.
            ExprKind::Defer(_) | ExprKind::DeferExpr(_) => {}
            _ => {}
        }
    }

    /// Scan an expression in a borrowed position (reference,
    /// field/index/method base, operator operand): its root
    /// binding is not moved, but nested calls etc. still run.
    fn scan_moves_borrowed(&self, e: &Expr, scope: &mut Vec<Vec<VarInfo>>) {
        match &e.kind {
            ExprKind::Name(_) => {}
            ExprKind::Field(base, _) => self.scan_moves_borrowed(base, scope),
            ExprKind::Index(base, index) => {
                self.scan_moves_borrowed(base, scope);
                self.scan_moves_expr(index, scope);
            }
            ExprKind::Unary(UnOp::Ref | UnOp::RefMut, inner) => {
                self.scan_moves_borrowed(inner, scope)
            }
            _ => self.scan_moves_expr(e, scope),
        }
    }

    fn scan_moves_call(&self, callee: &Expr, args: &[Expr], scope: &mut Vec<Vec<VarInfo>>) {
        match &callee.kind {
            ExprKind::Name(name) => self.scan_moves_named_call(name, args, scope),
            ExprKind::Field(receiver, method) => {
                if self.owned_self_methods.contains(method) {
                    self.scan_moves_expr(receiver, scope);
                } else {
                    self.scan_moves_borrowed(receiver, scope);
                }
                for arg in args {
                    self.scan_moves_expr(arg, scope);
                }
            }
            _ => {
                self.scan_moves_borrowed(callee, scope);
                for arg in args {
                    self.scan_moves_expr(arg, scope);
                }
            }
        }
    }

    fn scan_moves_named_call(&self, name: &str, args: &[Expr], scope: &mut Vec<Vec<VarInfo>>) {
        // Printing/rendering builtins borrow their argument.
        if matches!(
            name,
            "print" | "println" | "eprint" | "eprintln" | "to_string" | "debug_render"
        ) {
            for arg in args {
                self.scan_moves_borrowed(arg, scope);
            }
            return;
        }
        match self.fns.get(name) {
            Some((params, _, _, _)) => {
                for (i, arg) in args.iter().enumerate() {
                    match params.get(i) {
                        // A reference parameter reborrows: the
                        // caller's binding stays alive.
                        Some(TypeExpr::Ref(_, _, _)) => self.scan_moves_borrowed(arg, scope),
                        _ => self.scan_moves_expr(arg, scope),
                    }
                }
            }
            // Unknown callee (builtin/std): assume by-value.
            None => {
                for arg in args {
                    self.scan_moves_expr(arg, scope);
                }
            }
        }
    }

    fn scan_moves_block(&self, block: &Block, scope: &mut Vec<Vec<VarInfo>>) {
        for stmt in &block.stmts {
            self.scan_moves_stmt(stmt, scope);
        }
        if let Some(tail) = &block.tail {
            self.scan_moves_expr(tail, scope);
        }
    }

    fn scan_moves_stmt(&self, stmt: &Stmt, scope: &mut Vec<Vec<VarInfo>>) {
        match stmt {
            Stmt::Let { value, .. } | Stmt::LetTuple { value, .. } => {
                self.scan_moves_expr(value, scope)
            }
            Stmt::Assign {
                place,
                value,
                compound,
                ..
            } => {
                self.scan_moves_expr(value, scope);
                // Index/field places borrow their root (the
                // index expression itself still evaluates).
                if let ExprKind::Index(base, index) = &place.kind {
                    self.scan_moves_borrowed(base, scope);
                    self.scan_moves_expr(index, scope);
                }
                if compound.is_none() {
                    // Plain assignment to a binding revives it.
                    if let ExprKind::Name(name) = &place.kind {
                        self.mark_revived(scope, name);
                    }
                }
            }
            Stmt::Return(value, _) => {
                if let Some(value) = value {
                    self.scan_moves_expr(value, scope);
                }
            }
            Stmt::If { cond, then, els, .. } => {
                self.scan_moves_expr(cond, scope);
                let before = snapshot_moved(scope);
                self.scan_moves_block(then, scope);
                let then_end = snapshot_moved(scope);
                restore_moved(scope, &before);
                if let Some(els) = els {
                    match &**els {
                        StmtOrBlock::Block(block) => self.scan_moves_block(block, scope),
                        StmtOrBlock::If(inner) => self.scan_moves_stmt(inner, scope),
                    }
                }
                let else_end = snapshot_moved(scope);
                merge_moved(scope, &then_end, &else_end);
            }
            Stmt::While { cond, body, .. } => {
                // The body may run zero times or many: merge
                // the entry state with the body-end state.
                let before = snapshot_moved(scope);
                self.scan_moves_expr(cond, scope);
                self.scan_moves_block(body, scope);
                let end = snapshot_moved(scope);
                merge_moved(scope, &before, &end);
            }
            Stmt::For { from, to, body, .. } => {
                self.scan_moves_expr(from, scope);
                self.scan_moves_expr(to, scope);
                let before = snapshot_moved(scope);
                self.scan_moves_block(body, scope);
                let end = snapshot_moved(scope);
                merge_moved(scope, &before, &end);
            }
            Stmt::ForEach { iter, body, .. } => {
                self.scan_moves_borrowed(iter, scope);
                let before = snapshot_moved(scope);
                self.scan_moves_block(body, scope);
                let end = snapshot_moved(scope);
                merge_moved(scope, &before, &end);
            }
            Stmt::Expr(e) => self.scan_moves_expr(e, scope),
            Stmt::LocalFn(decl) => {
                let mut reads = Vec::new();
                let mut bound: Vec<String> =
                    decl.params.iter().map(|(n, _, _)| n.clone()).collect();
                collect_names_block(&decl.body, &mut reads, &mut bound);
                for name in reads {
                    self.mark_moved(scope, &name);
                }
            }
            _ => {}
        }
    }

    /// Pre-mark bindings a loop body moves, so the snapshot
    /// at the top of the body is also valid on later
    /// iterations (the checker checks the body twice).
    /// Reassignment inside the body revives a binding for the
    /// statements after it.
    fn premark_loop_moves(&self, cond: Option<&Expr>, body: &Block, scope: &mut Vec<Vec<VarInfo>>) {
        let mut probe = scope.clone();
        if let Some(cond) = cond {
            self.scan_moves_expr(cond, &mut probe);
        }
        self.scan_moves_block(body, &mut probe);
        let end = snapshot_moved(&probe);
        let before = snapshot_moved(scope);
        merge_moved(scope, &before, &end);
    }

    /// Mutable scalar/String locals and parameters, plus
    /// (closure11) scalar/String fields of mutable struct
    /// locals as `name.field` entries, recursing into nested
    /// struct fields (closure12, `name.inner.field`, depth
    /// capped so recursive struct types terminate).
    fn settable_vars(&self, scope: &[Vec<VarInfo>]) -> Vec<VarInfo> {
        fn expand(
            ctx: &Ctx,
            out: &mut Vec<VarInfo>,
            prefix: &str,
            place_prefix: &str,
            ty: &Option<TypeExpr>,
            depth: usize,
        ) {
            if depth > 4 {
                return;
            }
            // Closure27-e: expand through references and
            // generic struct/class instances too, with the
            // instance's type arguments substituted, so
            // `self.field` / `p.field` (and concrete fields
            // of a generic owner) are settable. A field
            // whose type still mentions a type parameter is
            // not a concrete scalar/String and stays out.
            let fields: Option<Vec<(String, TypeExpr)>> = match ty {
                Some(TypeExpr::Ref(_, inner, _)) => {
                    expand(
                        ctx,
                        out,
                        prefix,
                        place_prefix,
                        &Some((**inner).clone()),
                        depth,
                    );
                    None
                }
                Some(TypeExpr::Named(struct_name, _)) => {
                    ctx.structs.get(struct_name).cloned().or_else(|| {
                        ctx.generic_structs
                            .get(struct_name)
                            .map(|(_, fields)| fields.clone())
                    })
                }
                Some(TypeExpr::Generic(struct_name, args, _)) => ctx
                    .generic_structs
                    .get(struct_name)
                    .map(|(params, fields)| {
                        let map: HashMap<String, TypeExpr> =
                            params.iter().cloned().zip(args.iter().cloned()).collect();
                        fields
                            .iter()
                            .map(|(field, field_ty)| (field.clone(), substitute_ty(field_ty, &map)))
                            .collect()
                    }),
                _ => None,
            };
            if let Some(fields) = fields {
                for (field, field_ty) in fields {
                    if field.starts_with('$') {
                        continue;
                    }
                    let name = format!("{prefix}.{field}");
                    let place = format!("{place_prefix}.{field}");
                    if is_settable_ty(&Some(field_ty.clone())) {
                        out.push(VarInfo {
                            name: name.clone(),
                            ty: Some(field_ty.clone()),
                            mutable: true,
                            place: Some(place.clone()),
                            moved: false,
                        });
                    }
                    expand(ctx, out, &name, &place, &Some(field_ty.clone()), depth + 1);
                }
            }
        }
        let mut out: Vec<VarInfo> = Vec::new();
        for var in visible_vars(scope) {
            if !var.mutable || var.moved {
                continue;
            }
            if is_settable_ty(&var.ty) {
                out.push(var.clone());
            }
            expand(
                self,
                &mut out,
                &var.name,
                var.place.as_deref().unwrap_or(&var.name),
                &var.ty,
                1,
            );
        }
        out
    }
}

fn stmt_span(stmt: &Stmt) -> Span {
    match stmt {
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

impl Ctx {
    fn instrument_block(
        &mut self,
        block: &Block,
        fn_name: &str,
        file_idx: usize,
        scope: &mut Vec<Vec<VarInfo>>,
    ) -> Block {
        scope.push(Vec::new());
        let mut stmts: Vec<Stmt> = Vec::new();
        for stmt in &block.stmts {
            let span = stmt_span(stmt);
            let line = span.line % self.line_offset.max(1);
            if self.mode == Mode::Coverage {
                stmts.push(self.lock_stmt(span));
                stmts.push(self.marker_stmt(
                    span,
                    COV_MARKER,
                    "line",
                    fn_name,
                    line,
                    file_idx,
                    &[],
                ));
                stmts.push(self.unlock_stmt(span));
                self.lines.push((file_idx, fn_name.to_string(), line));
                stmts.push(self.instrument_stmt(stmt, fn_name, file_idx, scope));
                match stmt {
                    Stmt::Let {
                        name,
                        mutable,
                        ty,
                        value,
                        ..
                    } => {
                        let inferred = ty.clone().or_else(|| self.infer(value, scope));
                        scope.last_mut().expect("frame").push(VarInfo {
                            name: name.clone(),
                            ty: inferred,
                            mutable: *mutable,
                            place: None,
                            moved: false,
                        });
                    }
                    Stmt::LetTuple { names, mutable, .. } => {
                        for n in names {
                            scope.last_mut().expect("frame").push(VarInfo {
                                name: n.clone(),
                                ty: None,
                                mutable: *mutable,
                                place: None,
                                moved: false,
                            });
                        }
                    }
                    _ => {}
                }
                continue;
            }
            let vars = visible_vars(scope);
            stmts.push(self.lock_stmt(span));
            stmts.push(self.marker_stmt(span, LINE_MARKER, "line", fn_name, line, file_idx, &vars));
            let settable = self.settable_vars(scope);
            if !settable.is_empty() {
                let entry = self
                    .settable
                    .entry((file_idx, fn_name.to_string(), line))
                    .or_default();
                for v in &settable {
                    let kind = match &v.ty {
                        Some(TypeExpr::Named(n, _)) if n == "Int" => "int",
                        Some(TypeExpr::Named(n, _)) if n == "Bool" => "bool",
                        Some(TypeExpr::Named(n, _)) if n == "Float" => "float",
                        _ => "string",
                    };
                    let pair = (v.name.clone(), kind.to_string());
                    if !entry.contains(&pair) {
                        entry.push(pair);
                    }
                }
            }
            self.lines.push((file_idx, fn_name.to_string(), line));
            stmts.extend(self.wait_stmts(span, &settable));
            stmts.push(self.unlock_stmt(span));
            stmts.push(self.instrument_stmt(stmt, fn_name, file_idx, scope));
            // Bindings this statement moves are gone from the
            // next statement's snapshot (and `set` list);
            // plain reassignment revives a binding. Scanned
            // before the `let` binding below is pushed, so an
            // initializer moving an outer binding marks that
            // outer binding, not the new one.
            self.scan_moves_stmt(stmt, scope);
            self.apply_stmt_moves(stmt, scope);
            // The binding a `let` introduces is visible from the
            // next statement on.
            match stmt {
                Stmt::Let {
                    name,
                    mutable,
                    ty,
                    value,
                    ..
                } => {
                    let inferred = ty.clone().or_else(|| self.infer(value, scope));
                    scope.last_mut().expect("frame").push(VarInfo {
                        name: name.clone(),
                        ty: inferred,
                        mutable: *mutable,
                        place: None,
                        moved: false,
                    });
                }
                Stmt::LetTuple { names, mutable, .. } => {
                    for n in names {
                        scope.last_mut().expect("frame").push(VarInfo {
                            name: n.clone(),
                            ty: None,
                            mutable: *mutable,
                            place: None,
                            moved: false,
                        });
                    }
                }
                _ => {}
            }
        }
        // Closure batch 16: a tail expression is a
        // coverable line too (it was previously not
        // counted, so a function ending in a tail
        // expression understated its coverage).
        if self.mode == Mode::Coverage {
            if let Some(tail_expr) = &block.tail {
                let span = tail_expr.span;
                let line = span.line % self.line_offset.max(1);
                stmts.push(self.lock_stmt(span));
                stmts.push(self.marker_stmt(
                    span,
                    COV_MARKER,
                    "line",
                    fn_name,
                    line,
                    file_idx,
                    &[],
                ));
                stmts.push(self.unlock_stmt(span));
                self.lines.push((file_idx, fn_name.to_string(), line));
            }
        }
        let tail = block
            .tail
            .as_ref()
            .map(|tail| Box::new(self.instrument_expr(tail, fn_name, file_idx, scope)));
        let out = Block {
            stmts,
            tail,
            span: block.span,
        };
        scope.pop();
        out
    }

    fn instrument_stmt(
        &mut self,
        stmt: &Stmt,
        fn_name: &str,
        file_idx: usize,
        scope: &mut Vec<Vec<VarInfo>>,
    ) -> Stmt {
        match stmt {
            Stmt::If {
                cond,
                then,
                els,
                span,
            } => {
                let cond_i = self.instrument_expr(cond, fn_name, file_idx, scope);
                self.scan_moves_expr(cond, scope);
                // Each branch starts from the same moved
                // state; the state after the `if` merges both
                // branch ends (moved on either path is moved).
                let before = snapshot_moved(scope);
                let then = self.instrument_block(then, fn_name, file_idx, scope);
                let then_end = snapshot_moved(scope);
                restore_moved(scope, &before);
                let els = els.as_ref().map(|e| {
                    Box::new(match &**e {
                        StmtOrBlock::Block(b) => {
                            StmtOrBlock::Block(self.instrument_block(b, fn_name, file_idx, scope))
                        }
                        StmtOrBlock::If(inner) => {
                            // else-if: instrument as a one-statement
                            // block so its line event and branches
                            // are covered, then unwrap.
                            let wrapped = Block {
                                stmts: vec![(**inner).clone()],
                                tail: None,
                                span: *span,
                            };
                            let done = self.instrument_block(&wrapped, fn_name, file_idx, scope);
                            // done.stmts = [line marker, wait..., if]
                            // Keep them all as a block: semantics of
                            // else { marker; if ... } == else if.
                            StmtOrBlock::Block(done)
                        }
                    })
                });
                let else_end = snapshot_moved(scope);
                merge_moved(scope, &then_end, &else_end);
                Stmt::If {
                    cond: cond_i,
                    then,
                    els,
                    span: *span,
                }
            }
            Stmt::While {
                cond,
                body,
                span,
                label,
                ..
            } => {
                let before = snapshot_moved(scope);
                let cond_i = self.instrument_expr(cond, fn_name, file_idx, scope);
                self.scan_moves_expr(cond, scope);
                // Bindings the body moves are already gone at
                // the top of later iterations.
                self.premark_loop_moves(Some(cond), body, scope);
                let body = self.instrument_block(body, fn_name, file_idx, scope);
                let end = snapshot_moved(scope);
                // Zero iterations are possible: merge entry
                // state with body-end state.
                merge_moved(scope, &before, &end);
                Stmt::While {
                    is_loop: false,
                    invariants: Vec::new(),
                    variant: None,
                    cond: cond_i,
                    body,
                    span: *span,
                    label: label.clone(),
                }
            }
            Stmt::For {
                name,
                span,
                from,
                to,
                inclusive,
                body,
                label,
                ..
            } => {
                let from_i = self.instrument_expr(from, fn_name, file_idx, scope);
                self.scan_moves_expr(from, scope);
                let to_i = self.instrument_expr(to, fn_name, file_idx, scope);
                self.scan_moves_expr(to, scope);
                let before = snapshot_moved(scope);
                scope.push(vec![VarInfo {
                    name: name.clone(),
                    ty: Some(named("Int", *span)),
                    mutable: false,
                    place: None,
                    moved: false,
                }]);
                self.premark_loop_moves(None, body, scope);
                let body = self.instrument_block(body, fn_name, file_idx, scope);
                scope.pop();
                let end = snapshot_moved(scope);
                merge_moved(scope, &before, &end);
                Stmt::For {
                    invariants: Vec::new(),
                    variant: None,
                    name: name.clone(),
                    span: *span,
                    from: from_i,
                    to: to_i,
                    inclusive: *inclusive,
                    body,
                    label: label.clone(),
                }
            }
            Stmt::ForEach {
                name,
                pattern,
                span,
                iter,
                body,
                label,
                ..
            } => {
                let elem_ty = match self.infer(iter, scope) {
                    Some(TypeExpr::List(elem, _)) => Some(*elem),
                    Some(TypeExpr::Ref(_, inner, _)) => match *inner {
                        TypeExpr::List(elem, _) => Some(*elem),
                        _ => None,
                    },
                    _ => None,
                };
                let iter_i = self.instrument_expr(iter, fn_name, file_idx, scope);
                self.scan_moves_borrowed(iter, scope);
                let before = snapshot_moved(scope);
                // Closure63-a: snapshot the pattern's
                // bindings, typed from the element type
                // like a match arm's, not the synthetic
                // element name.
                let frame: Vec<VarInfo> = match pattern {
                    Some(pat) => self
                        .pattern_binding_types(pat, &elem_ty)
                        .into_iter()
                        .map(|(bname, bty)| VarInfo {
                            name: bname,
                            ty: bty,
                            mutable: false,
                            place: None,
                            moved: false,
                        })
                        .collect(),
                    None => vec![VarInfo {
                        name: name.clone(),
                        ty: elem_ty,
                        mutable: false,
                        place: None,
                        moved: false,
                    }],
                };
                // Closure68-a: the iterable moves into
                // the loop; body snapshots must not
                // borrow it.
                // (State after the loop is merged from
                // `before`/`end` above, so the saved flags
                // are not restored separately.)
                let _ = self.mark_expr_moves(&iter, scope);
                scope.push(frame);
                self.premark_loop_moves(None, body, scope);
                let body = self.instrument_block(body, fn_name, file_idx, scope);
                scope.pop();
                let end = snapshot_moved(scope);
                merge_moved(scope, &before, &end);
                Stmt::ForEach {
                    invariants: Vec::new(),
                    variant: None,
                    name: name.clone(),
                    pattern: pattern.clone(),
                    span: *span,
                    iter: iter_i,
                    body,
                    label: label.clone(),
                }
            }
            Stmt::Let {
                name,
                span,
                mutable,
                ty,
                value,
            } => Stmt::Let {
                name: name.clone(),
                span: *span,
                mutable: *mutable,
                ty: ty.clone(),
                value: self.instrument_expr(value, fn_name, file_idx, scope),
            },
            Stmt::LetTuple {
                names,
                span,
                mutable,
                value,
            } => Stmt::LetTuple {
                names: names.clone(),
                span: *span,
                mutable: *mutable,
                value: self.instrument_expr(value, fn_name, file_idx, scope),
            },
            Stmt::Assign {
                place,
                value,
                span,
                compound,
            } => Stmt::Assign {
                place: self.instrument_expr(place, fn_name, file_idx, scope),
                value: self.instrument_expr(value, fn_name, file_idx, scope),
                span: *span,
                compound: *compound,
            },
            Stmt::Return(value, span) => Stmt::Return(
                value
                    .as_ref()
                    .map(|v| self.instrument_expr(v, fn_name, file_idx, scope)),
                *span,
            ),
            Stmt::Expr(e) => Stmt::Expr(self.instrument_expr(e, fn_name, file_idx, scope)),
            other => other.clone(),
        }
    }

    /// Line-event prefix for an expression-position pause
    /// (match arm / closure body): marker + wait in debug
    /// mode, coverage marker in coverage mode. Registers
    /// the line and its settable variables like a
    /// statement line does.
    fn expr_pause_stmts(
        &mut self,
        span: Span,
        fn_name: &str,
        file_idx: usize,
        scope: &[Vec<VarInfo>],
    ) -> Vec<Stmt> {
        let line = span.line % self.line_offset.max(1);
        self.lines.push((file_idx, fn_name.to_string(), line));
        if self.mode == Mode::Coverage {
            return vec![
                self.lock_stmt(span),
                self.marker_stmt(span, COV_MARKER, "line", fn_name, line, file_idx, &[]),
                self.unlock_stmt(span),
            ];
        }
        let vars = visible_vars(scope);
        let settable = self.settable_vars(scope);
        if !settable.is_empty() {
            let entry = self
                .settable
                .entry((file_idx, fn_name.to_string(), line))
                .or_default();
            for v in &settable {
                let kind = match &v.ty {
                    Some(TypeExpr::Named(n, _)) if n == "Int" => "int",
                    Some(TypeExpr::Named(n, _)) if n == "Bool" => "bool",
                    Some(TypeExpr::Named(n, _)) if n == "Float" => "float",
                    _ => "string",
                };
                let pair = (v.name.clone(), kind.to_string());
                if !entry.contains(&pair) {
                    entry.push(pair);
                }
            }
        }
        let mut stmts = vec![
            self.lock_stmt(span),
            self.marker_stmt(span, LINE_MARKER, "line", fn_name, line, file_idx, &vars),
        ];
        stmts.extend(self.wait_stmts(span, &settable));
        stmts.push(self.unlock_stmt(span));
        stmts
    }

    /// Instrument match arms, closures and
    /// expression-position blocks inside `e` (closure11),
    /// recursing through ordinary subexpressions. Async
    /// closures are left alone (their body runs on
    /// another thread and must not read debugger stdin).
    fn instrument_expr(
        &mut self,
        e: &Expr,
        fn_name: &str,
        file_idx: usize,
        scope: &mut Vec<Vec<VarInfo>>,
    ) -> Expr {
        let span = e.span;
        let kind = match &e.kind {
            ExprKind::Match(scrut, arms) => {
                // Closure16: binding types come from the
                // scrutinee type, so snapshots render real
                // values and scalar/String/struct bindings
                // are `set`-able through a mutable shadow
                // copy at the top of the arm body (the same
                // trick as parameters). The guard still
                // sees the original binding: it is evaluated
                // before the shadow exists, so `set` at an
                // arm pause affects the body, not the guard
                // decision already made.
                let scrut_ty = self.infer(scrut, scope);
                let scrut_i = self.instrument_expr(scrut, fn_name, file_idx, scope);
                // The scrutinee is consumed by the match:
                // arm snapshots must not render it, and each
                // arm starts from the same moved state.
                self.scan_moves_expr(scrut, scope);
                let before_arms = snapshot_moved(scope);
                let mut merged_arms: Option<Vec<Vec<bool>>> = None;
                let mut new_arms = Vec::new();
                for arm in arms {
                    restore_moved(scope, &before_arms);
                    let debug = self.mode == Mode::Debug;
                    let mut seen: Vec<String> = Vec::new();
                    let mut frame: Vec<VarInfo> = Vec::new();
                    for (name, ty) in self.pattern_binding_types(&arm.pattern, &scrut_ty) {
                        if seen.contains(&name) {
                            continue;
                        }
                        seen.push(name.clone());
                        let mutable = debug
                            && (is_settable_ty(&ty)
                                || matches!(&ty, Some(TypeExpr::Named(n, _))
                                    if self.structs.contains_key(n)));
                        frame.push(VarInfo {
                            name,
                            ty,
                            mutable,
                            place: None,
                            moved: false,
                        });
                    }
                    let shadow_decls: Vec<Stmt> = frame
                        .iter()
                        .filter(|var| var.mutable)
                        .map(|var| Stmt::Let {
                            name: var.name.clone(),
                            span: arm.span,
                            mutable: true,
                            ty: var.ty.clone(),
                            value: shadow_copy_expr(
                                arm.span,
                                name_expr(arm.span, &var.name),
                                &var.ty,
                            ),
                        })
                        .collect();
                    scope.push(frame);
                    let guard = arm
                        .guard
                        .as_ref()
                        .map(|g| self.instrument_expr(g, fn_name, file_idx, scope));
                    if let Some(g) = &arm.guard {
                        self.scan_moves_expr(g, scope);
                    }
                    let body = match &arm.body {
                        ArmBody::Block(block) => {
                            let mut inner = self.instrument_block(block, fn_name, file_idx, scope);
                            let mut stmts = shadow_decls;
                            stmts.extend(inner.stmts);
                            inner.stmts = stmts;
                            ArmBody::Block(inner)
                        }
                        ArmBody::Expr(body) => {
                            // Pause at the arm, then evaluate
                            // its expression as the block tail.
                            let mut stmts = shadow_decls;
                            stmts.extend(self.expr_pause_stmts(arm.span, fn_name, file_idx, scope));
                            let tail = self.instrument_expr(body, fn_name, file_idx, scope);
                            ArmBody::Block(Block {
                                stmts,
                                tail: Some(Box::new(tail)),
                                span: arm.span,
                            })
                        }
                    };
                    scope.pop();
                    let arm_end = snapshot_moved(scope);
                    merged_arms = Some(match merged_arms {
                        None => arm_end,
                        Some(prev) => {
                            let mut probe = scope.clone();
                            merge_moved(&mut probe, &prev, &arm_end);
                            snapshot_moved(&probe)
                        }
                    });
                    new_arms.push(Arm {
                        pattern: arm.pattern.clone(),
                        guard,
                        body,
                        span: arm.span,
                    });
                }
                if let Some(merged) = merged_arms {
                    restore_moved(scope, &merged);
                }
                ExprKind::Match(Box::new(scrut_i), new_arms)
            }
            ExprKind::Lambda { params, ret, body } => {
                // Captured outer variables are readable in
                // the snapshot but not settable here:
                // assigning a capture may not write through
                // to the outer binding.
                let saved_mutable: Vec<Vec<bool>> = scope
                    .iter()
                    .map(|frame| frame.iter().map(|v| v.mutable).collect())
                    .collect();
                for frame in scope.iter_mut() {
                    for var in frame.iter_mut() {
                        var.mutable = false;
                    }
                }
                // Captures are alive inside the closure; moves
                // inside its body do not persist outside it
                // (the capture move at creation is applied by
                // the enclosing statement's scan).
                let saved_moved = snapshot_moved(scope);
                // Only bindings the closure body actually
                // reads may appear in its snapshots: rendering
                // any other outer binding inside the closure
                // would capture (and move) it at creation,
                // even though the original program never
                // captures it and may use it afterwards.
                {
                    let mut reads = Vec::new();
                    let mut bound: Vec<String> =
                        params.iter().map(|(n, _, _)| n.clone()).collect();
                    collect_names_expr(body, &mut reads, &mut bound);
                    for frame in scope.iter_mut() {
                        for var in frame.iter_mut() {
                            if !reads.contains(&var.name) || bound.contains(&var.name) {
                                var.moved = true;
                            }
                        }
                    }
                }
                // Closure12: in debug mode closure parameters
                // are shadowed by mutable copies (same trick
                // as function parameters), so `set <param>`
                // and `set <param>.field` work at pauses
                // inside the closure. Closure27-e: reference
                // parameters classify like function ones.
                let debug = self.mode == Mode::Debug;
                let classified: Vec<(VarInfo, Shadow)> = params
                    .iter()
                    .map(|(name, ty, _)| match ty {
                        Some(ty) => self.param_info(name, ty, None, debug),
                        None => (
                            VarInfo {
                                name: name.clone(),
                                ty: None,
                                mutable: false,
                                place: None,
                                moved: false,
                            },
                            Shadow::None,
                        ),
                    })
                    .collect();
                let shadowed = |name: &str| {
                    classified
                        .iter()
                        .any(|(var, shadow)| var.name == name && *shadow == Shadow::Copy)
                };
                scope.push(classified.iter().map(|(var, _)| var.clone()).collect());
                let shadow_decls: Vec<Stmt> = classified
                    .iter()
                    .filter(|(_, shadow)| *shadow == Shadow::Copy)
                    .map(|(var, _)| Stmt::Let {
                        name: var.name.clone(),
                        span,
                        mutable: true,
                        ty: var.ty.clone(),
                        value: shadow_copy_expr(
                            span,
                            name_expr(span, &format!("{}param_{}", self.prefix, var.name)),
                            &var.ty,
                        ),
                    })
                    .collect();
                let new_body = match &body.kind {
                    ExprKind::Block(block) => {
                        let mut inner = self.instrument_block(block, fn_name, file_idx, scope);
                        let mut stmts = shadow_decls;
                        stmts.extend(inner.stmts);
                        inner.stmts = stmts;
                        expr(body.span, ExprKind::Block(inner))
                    }
                    _ => {
                        let mut stmts = shadow_decls;
                        stmts.extend(self.expr_pause_stmts(body.span, fn_name, file_idx, scope));
                        let tail = self.instrument_expr(body, fn_name, file_idx, scope);
                        expr(
                            body.span,
                            ExprKind::Block(Block {
                                stmts,
                                tail: Some(Box::new(tail)),
                                span: body.span,
                            }),
                        )
                    }
                };
                scope.pop();
                for (frame, saved) in scope.iter_mut().zip(saved_mutable.iter()) {
                    for (var, mutable) in frame.iter_mut().zip(saved.iter()) {
                        var.mutable = *mutable;
                    }
                }
                restore_moved(scope, &saved_moved);
                ExprKind::Lambda {
                    params: params
                        .iter()
                        .map(|(name, ty, pspan)| {
                            if shadowed(name) {
                                (format!("{}param_{name}", self.prefix), ty.clone(), *pspan)
                            } else {
                                (name.clone(), ty.clone(), *pspan)
                            }
                        })
                        .collect(),
                    ret: ret.clone(),
                    body: Box::new(new_body),
                }
            }
            ExprKind::Block(block) => {
                ExprKind::Block(self.instrument_block(block, fn_name, file_idx, scope))
            }
            ExprKind::If(cond, then, els) => {
                let cond_i = self.instrument_expr(cond, fn_name, file_idx, scope);
                self.scan_moves_expr(cond, scope);
                let before = snapshot_moved(scope);
                let then = self.instrument_block(then, fn_name, file_idx, scope);
                let then_end = snapshot_moved(scope);
                restore_moved(scope, &before);
                let els = self.instrument_block(els, fn_name, file_idx, scope);
                let else_end = snapshot_moved(scope);
                merge_moved(scope, &then_end, &else_end);
                ExprKind::If(Box::new(cond_i), then, els)
            }
            ExprKind::Call(callee, args) => ExprKind::Call(
                Box::new(self.instrument_expr(callee, fn_name, file_idx, scope)),
                args.iter()
                    .map(|a| self.instrument_expr(a, fn_name, file_idx, scope))
                    .collect(),
            ),
            ExprKind::Binary(op, a, b) => ExprKind::Binary(
                *op,
                Box::new(self.instrument_expr(a, fn_name, file_idx, scope)),
                Box::new(self.instrument_expr(b, fn_name, file_idx, scope)),
            ),
            ExprKind::Unary(op, inner) => ExprKind::Unary(
                *op,
                Box::new(self.instrument_expr(inner, fn_name, file_idx, scope)),
            ),
            ExprKind::Field(base, field) => ExprKind::Field(
                Box::new(self.instrument_expr(base, fn_name, file_idx, scope)),
                field.clone(),
            ),
            ExprKind::Index(base, index) => ExprKind::Index(
                Box::new(self.instrument_expr(base, fn_name, file_idx, scope)),
                Box::new(self.instrument_expr(index, fn_name, file_idx, scope)),
            ),
            ExprKind::StructLit(name, fields) => ExprKind::StructLit(
                name.clone(),
                fields
                    .iter()
                    .map(|(field, value, fspan)| {
                        (
                            field.clone(),
                            self.instrument_expr(value, fn_name, file_idx, scope),
                            *fspan,
                        )
                    })
                    .collect(),
            ),
            ExprKind::ListLit(items) => ExprKind::ListLit(
                items
                    .iter()
                    .map(|item| self.instrument_expr(item, fn_name, file_idx, scope))
                    .collect(),
            ),
            ExprKind::TupleLit(items) => ExprKind::TupleLit(
                items
                    .iter()
                    .map(|item| self.instrument_expr(item, fn_name, file_idx, scope))
                    .collect(),
            ),
            ExprKind::Try(inner) => ExprKind::Try(Box::new(
                self.instrument_expr(inner, fn_name, file_idx, scope),
            )),
            ExprKind::Await(inner) => ExprKind::Await(Box::new(
                self.instrument_expr(inner, fn_name, file_idx, scope),
            )),
            ExprKind::GenericCall(name, type_args, args) => ExprKind::GenericCall(
                name.clone(),
                type_args.clone(),
                args.iter()
                    .map(|a| self.instrument_expr(a, fn_name, file_idx, scope))
                    .collect(),
            ),
            ExprKind::Guard { cond, els } => ExprKind::Guard {
                cond: Box::new(self.instrument_expr(cond, fn_name, file_idx, scope)),
                els: self.instrument_block(els, fn_name, file_idx, scope),
            },
            other => other.clone(),
        };
        Expr { kind, span }
    }
}

// ---------- closure27-e: parameter classification ----------

fn owner_base(owner: &str) -> String {
    owner.split('<').next().unwrap_or(owner).trim().to_string()
}

/// Replace `Self` in a method parameter/return type with
/// the owning type's base name, so rendering and field
/// expansion know the concrete owner.
fn resolve_self_ty(ty: &TypeExpr, owner: Option<&str>) -> TypeExpr {
    let Some(owner) = owner else {
        return ty.clone();
    };
    match ty {
        TypeExpr::Named(n, span) if n == "Self" => TypeExpr::Named(owner_base(owner), *span),
        TypeExpr::Ref(m, inner, span) => {
            TypeExpr::Ref(*m, Box::new(resolve_self_ty(inner, Some(owner))), *span)
        }
        TypeExpr::Option(inner, span) => {
            TypeExpr::Option(Box::new(resolve_self_ty(inner, Some(owner))), *span)
        }
        TypeExpr::List(inner, span) => {
            TypeExpr::List(Box::new(resolve_self_ty(inner, Some(owner))), *span)
        }
        TypeExpr::Result(a, b, span) => TypeExpr::Result(
            Box::new(resolve_self_ty(a, Some(owner))),
            Box::new(resolve_self_ty(b, Some(owner))),
            *span,
        ),
        TypeExpr::Tuple(elems, span) => TypeExpr::Tuple(
            elems
                .iter()
                .map(|t| resolve_self_ty(t, Some(owner)))
                .collect(),
            *span,
        ),
        TypeExpr::Generic(name, args, span) => TypeExpr::Generic(
            if name == "Self" {
                owner_base(owner)
            } else {
                name.clone()
            },
            args.iter()
                .map(|t| resolve_self_ty(t, Some(owner)))
                .collect(),
            *span,
        ),
        _ => ty.clone(),
    }
}

/// How a parameter is made `set`-able in debug mode.
#[derive(Clone, Copy, PartialEq)]
enum Shadow {
    /// Keep the parameter name; fields assign through it
    /// (`&mut` struct/class/`self`), or it stays unsettable
    /// (shared reference, opaque type).
    None,
    /// Rename the parameter to `<prefix>param_<name>` and
    /// declare a mutable copy under the original name.
    Copy,
    /// Owned `self`: the parameter cannot be renamed (the
    /// checker requires the name `self`), so declare a
    /// mutable copy `<prefix>self` and rewrite body
    /// references to it; display/set keep the name `self`.
    SelfCopy,
}

impl Ctx {
    /// Classify one parameter for display/`set`
    /// (closure27-e): returns its VarInfo and shadow kind.
    /// `&mut` struct/class/`self` fields write through the
    /// heap object; owned `self` and scalar/String
    /// reference parameters get a shadow copy (execution
    /// inside the function sees `set`; a scalar/String
    /// reference's caller variable cannot be written
    /// through, matching the language ABI); shared
    /// `&self`/`&param` fields stay unsettable.
    fn param_info(
        &self,
        name: &str,
        ty: &TypeExpr,
        owner: Option<&str>,
        debug: bool,
    ) -> (VarInfo, Shadow) {
        let resolved = resolve_self_ty(ty, owner);
        if name == "$out" {
            return (
                VarInfo {
                    name: name.to_string(),
                    ty: Some(resolved),
                    mutable: false,
                    place: None,
                    moved: false,
                },
                Shadow::None,
            );
        }
        if let TypeExpr::Ref(mutable_ref, inner, _) = &resolved {
            let inner = (**inner).clone();
            let heap = matches!(&inner, TypeExpr::Named(n, _)
                if self.structs.contains_key(n) || self.generic_structs.contains_key(n))
                || matches!(&inner, TypeExpr::Generic(n, _, _)
                    if self.generic_structs.contains_key(n));
            if heap {
                return (
                    VarInfo {
                        name: name.to_string(),
                        ty: Some(inner),
                        mutable: debug && *mutable_ref,
                        place: None,
                        moved: false,
                    },
                    Shadow::None,
                );
            }
            if debug && is_settable_ty(&Some(inner.clone())) {
                return (
                    VarInfo {
                        name: name.to_string(),
                        ty: Some(inner),
                        mutable: true,
                        place: None,
                        moved: false,
                    },
                    Shadow::Copy,
                );
            }
            return (
                VarInfo {
                    name: name.to_string(),
                    ty: Some(resolved),
                    mutable: false,
                    place: None,
                    moved: false,
                },
                Shadow::None,
            );
        }
        if debug && name == "self" && owner.is_some() {
            return (
                VarInfo {
                    name: name.to_string(),
                    ty: Some(resolved),
                    mutable: true,
                    place: Some(format!("{}self", self.prefix)),
                    moved: false,
                },
                Shadow::SelfCopy,
            );
        }
        if debug {
            return (
                VarInfo {
                    name: name.to_string(),
                    ty: Some(resolved),
                    mutable: true,
                    place: None,
                    moved: false,
                },
                Shadow::Copy,
            );
        }
        (
            VarInfo {
                name: name.to_string(),
                ty: Some(resolved),
                mutable: false,
                place: None,
                moved: false,
            },
            Shadow::None,
        )
    }

    // ---------- closure27-e: trace return capture ----------

    /// Rewrite a method body so every return path first
    /// renders its value into `ret_var` (a String local):
    /// `return e;`, the tail expression, and `?`
    /// propagation (rewritten to a match whose error arm
    /// returns through the same capture). Nested lambda /
    /// async-lambda / local-function / defer bodies are
    /// not descended into: their returns are not this
    /// method's. The rendered string is captured before
    /// user defers run, so a defer mutating a returned
    /// heap object afterwards is not reflected.
    fn capture_returns_block(&self, block: &Block, ret_ty: &TypeExpr, ret_var: &str) -> Block {
        let stmts: Vec<Stmt> = block
            .stmts
            .iter()
            .flat_map(|stmt| self.capture_returns_stmt(stmt, ret_ty, ret_var))
            .collect();
        let tail = block.tail.as_ref().map(|tail| {
            let span = tail.span;
            let value = self.capture_returns_expr(tail, ret_ty, ret_var);
            let retv = format!("{}retv_{}_{}", self.prefix, span.line, span.col);
            Box::new(expr(
                span,
                ExprKind::Block(Block {
                    stmts: vec![
                        Stmt::Let {
                            name: retv.clone(),
                            span,
                            mutable: false,
                            ty: Some(ret_ty.clone()),
                            value,
                        },
                        Stmt::Assign {
                            place: name_expr(span, ret_var),
                            value: self.render(span, name_expr(span, &retv), ret_ty, false),
                            span,
                            compound: None,
                        },
                    ],
                    tail: Some(Box::new(name_expr(span, &retv))),
                    span,
                }),
            ))
        });
        Block {
            stmts,
            tail,
            span: block.span,
        }
    }

    fn capture_return_stmts(
        &self,
        value: Expr,
        span: Span,
        ret_ty: &TypeExpr,
        ret_var: &str,
    ) -> Vec<Stmt> {
        let retv = format!("{}retv_{}_{}", self.prefix, span.line, span.col);
        vec![
            Stmt::Let {
                name: retv.clone(),
                span,
                mutable: false,
                ty: Some(ret_ty.clone()),
                value,
            },
            Stmt::Assign {
                place: name_expr(span, ret_var),
                value: self.render(span, name_expr(span, &retv), ret_ty, false),
                span,
                compound: None,
            },
            Stmt::Return(Some(name_expr(span, &retv)), span),
        ]
    }

    fn capture_returns_stmt(&self, stmt: &Stmt, ret_ty: &TypeExpr, ret_var: &str) -> Vec<Stmt> {
        if let Stmt::Return(Some(value), span) = stmt {
            let value = self.capture_returns_expr(value, ret_ty, ret_var);
            return self.capture_return_stmts(value, *span, ret_ty, ret_var);
        }
        vec![match stmt {
            Stmt::If {
                cond,
                then,
                els,
                span,
            } => Stmt::If {
                cond: self.capture_returns_expr(cond, ret_ty, ret_var),
                then: self.capture_returns_block(then, ret_ty, ret_var),
                els: els.as_ref().map(|e| {
                    Box::new(match &**e {
                        StmtOrBlock::Block(b) => {
                            StmtOrBlock::Block(self.capture_returns_block(b, ret_ty, ret_var))
                        }
                        StmtOrBlock::If(inner) => StmtOrBlock::Block(Block {
                            stmts: self.capture_returns_stmt(inner, ret_ty, ret_var),
                            tail: None,
                            span: *span,
                        }),
                    })
                }),
                span: *span,
            },
            Stmt::While {
                is_loop,
                invariants,
                variant,
                cond,
                body,
                span,
                label,
            } => Stmt::While {
                is_loop: *is_loop,
                invariants: invariants.clone(),
                variant: variant.clone(),
                cond: self.capture_returns_expr(cond, ret_ty, ret_var),
                body: self.capture_returns_block(body, ret_ty, ret_var),
                span: *span,
                label: label.clone(),
            },
            Stmt::For {
                name,
                span,
                from,
                to,
                inclusive,
                body,
                label,
                invariants,
                variant,
            } => Stmt::For {
                name: name.clone(),
                span: *span,
                from: self.capture_returns_expr(from, ret_ty, ret_var),
                to: self.capture_returns_expr(to, ret_ty, ret_var),
                inclusive: *inclusive,
                body: self.capture_returns_block(body, ret_ty, ret_var),
                label: label.clone(),
                invariants: invariants.clone(),
                variant: variant.clone(),
            },
            Stmt::ForEach {
                name,
                pattern,
                span,
                iter,
                body,
                label,
                invariants,
                variant,
            } => Stmt::ForEach {
                name: name.clone(),
                pattern: pattern.clone(),
                span: *span,
                iter: self.capture_returns_expr(iter, ret_ty, ret_var),
                body: self.capture_returns_block(body, ret_ty, ret_var),
                label: label.clone(),
                invariants: invariants.clone(),
                variant: variant.clone(),
            },
            Stmt::Let {
                name,
                span,
                mutable,
                ty,
                value,
            } => Stmt::Let {
                name: name.clone(),
                span: *span,
                mutable: *mutable,
                ty: ty.clone(),
                value: self.capture_returns_expr(value, ret_ty, ret_var),
            },
            Stmt::LetTuple {
                names,
                span,
                mutable,
                value,
            } => Stmt::LetTuple {
                names: names.clone(),
                span: *span,
                mutable: *mutable,
                value: self.capture_returns_expr(value, ret_ty, ret_var),
            },
            Stmt::Assign {
                place,
                value,
                span,
                compound,
            } => Stmt::Assign {
                place: place.clone(),
                value: self.capture_returns_expr(value, ret_ty, ret_var),
                span: *span,
                compound: *compound,
            },
            Stmt::Expr(e) => Stmt::Expr(self.capture_returns_expr(e, ret_ty, ret_var)),
            // LocalFn returns are the local function's;
            // formatter-only let-chain forms are desugared
            // before instrumentation in a normal parse.
            other => other.clone(),
        }]
    }

    fn capture_returns_expr(&self, e: &Expr, ret_ty: &TypeExpr, ret_var: &str) -> Expr {
        let span = e.span;
        let kind = match &e.kind {
            ExprKind::Try(inner) => {
                let inner = self.capture_returns_expr(inner, ret_ty, ret_var);
                // Rewrite `inner?` to a match whose
                // propagated arm returns through capture.
                // The method's return type decides Result
                // vs Option; anything else stays as-is.
                match ret_ty {
                    TypeExpr::Result(_, _, _) => {
                        let v = format!("{}tryv", self.prefix);
                        let err = format!("{}trye", self.prefix);
                        let propagated = expr(
                            span,
                            ExprKind::Call(
                                Box::new(expr(
                                    span,
                                    ExprKind::Qualified(vec![
                                        "Result".to_string(),
                                        "Err".to_string(),
                                    ]),
                                )),
                                vec![name_expr(span, &err)],
                            ),
                        );
                        ExprKind::Match(
                            Box::new(inner),
                            vec![
                                Arm {
                                    pattern: Pattern::Variant(
                                        "Ok".to_string(),
                                        Pattern::bindings(vec![v.clone()]),
                                    ),
                                    guard: None,
                                    body: ArmBody::Expr(name_expr(span, &v)),
                                    span,
                                },
                                Arm {
                                    pattern: Pattern::Variant(
                                        "Err".to_string(),
                                        Pattern::bindings(vec![err.clone()]),
                                    ),
                                    guard: None,
                                    body: ArmBody::Block(Block {
                                        stmts: self.capture_return_stmts(
                                            propagated, span, ret_ty, ret_var,
                                        ),
                                        tail: None,
                                        span,
                                    }),
                                    span,
                                },
                            ],
                        )
                    }
                    TypeExpr::Option(_, _) => {
                        let v = format!("{}tryv", self.prefix);
                        let propagated = expr(
                            span,
                            ExprKind::Qualified(vec!["Option".to_string(), "None".to_string()]),
                        );
                        ExprKind::Match(
                            Box::new(inner),
                            vec![
                                Arm {
                                    pattern: Pattern::Variant(
                                        "Some".to_string(),
                                        Pattern::bindings(vec![v.clone()]),
                                    ),
                                    guard: None,
                                    body: ArmBody::Expr(name_expr(span, &v)),
                                    span,
                                },
                                Arm {
                                    pattern: Pattern::Variant("None".to_string(), Vec::new()),
                                    guard: None,
                                    body: ArmBody::Block(Block {
                                        stmts: self.capture_return_stmts(
                                            propagated, span, ret_ty, ret_var,
                                        ),
                                        tail: None,
                                        span,
                                    }),
                                    span,
                                },
                            ],
                        )
                    }
                    _ => ExprKind::Try(Box::new(inner)),
                }
            }
            ExprKind::Match(scrut, arms) => ExprKind::Match(
                Box::new(self.capture_returns_expr(scrut, ret_ty, ret_var)),
                arms.iter()
                    .map(|arm| Arm {
                        pattern: arm.pattern.clone(),
                        guard: arm
                            .guard
                            .as_ref()
                            .map(|g| self.capture_returns_expr(g, ret_ty, ret_var)),
                        body: match &arm.body {
                            ArmBody::Expr(body) => {
                                ArmBody::Expr(self.capture_returns_expr(body, ret_ty, ret_var))
                            }
                            ArmBody::Block(block) => {
                                ArmBody::Block(self.capture_returns_block(block, ret_ty, ret_var))
                            }
                        },
                        span: arm.span,
                    })
                    .collect(),
            ),
            ExprKind::Block(block) => {
                // A block expression's tail is not the
                // method's return; only its statements can
                // return from the method.
                let mut inner = self.capture_returns_block(
                    &Block {
                        stmts: block.stmts.clone(),
                        tail: None,
                        span: block.span,
                    },
                    ret_ty,
                    ret_var,
                );
                inner.tail = block
                    .tail
                    .as_ref()
                    .map(|tail| Box::new(self.capture_returns_expr(tail, ret_ty, ret_var)));
                ExprKind::Block(inner)
            }
            ExprKind::If(cond, then, els) => {
                let capture_branch = |ctx: &Ctx, block: &Block| {
                    let mut inner = ctx.capture_returns_block(
                        &Block {
                            stmts: block.stmts.clone(),
                            tail: None,
                            span: block.span,
                        },
                        ret_ty,
                        ret_var,
                    );
                    inner.tail = block
                        .tail
                        .as_ref()
                        .map(|tail| Box::new(ctx.capture_returns_expr(tail, ret_ty, ret_var)));
                    inner
                };
                ExprKind::If(
                    Box::new(self.capture_returns_expr(cond, ret_ty, ret_var)),
                    capture_branch(self, then),
                    capture_branch(self, els),
                )
            }
            ExprKind::Guard { cond, els } => ExprKind::Guard {
                cond: Box::new(self.capture_returns_expr(cond, ret_ty, ret_var)),
                els: self.capture_returns_block(els, ret_ty, ret_var),
            },
            ExprKind::Call(callee, args) => ExprKind::Call(
                Box::new(self.capture_returns_expr(callee, ret_ty, ret_var)),
                args.iter()
                    .map(|a| self.capture_returns_expr(a, ret_ty, ret_var))
                    .collect(),
            ),
            ExprKind::GenericCall(name, type_args, args) => ExprKind::GenericCall(
                name.clone(),
                type_args.clone(),
                args.iter()
                    .map(|a| self.capture_returns_expr(a, ret_ty, ret_var))
                    .collect(),
            ),
            ExprKind::Binary(op, a, b) => ExprKind::Binary(
                *op,
                Box::new(self.capture_returns_expr(a, ret_ty, ret_var)),
                Box::new(self.capture_returns_expr(b, ret_ty, ret_var)),
            ),
            ExprKind::Unary(op, inner) => ExprKind::Unary(
                *op,
                Box::new(self.capture_returns_expr(inner, ret_ty, ret_var)),
            ),
            ExprKind::Field(base, field) => ExprKind::Field(
                Box::new(self.capture_returns_expr(base, ret_ty, ret_var)),
                field.clone(),
            ),
            ExprKind::Index(base, index) => ExprKind::Index(
                Box::new(self.capture_returns_expr(base, ret_ty, ret_var)),
                Box::new(self.capture_returns_expr(index, ret_ty, ret_var)),
            ),
            ExprKind::StructLit(name, fields) => ExprKind::StructLit(
                name.clone(),
                fields
                    .iter()
                    .map(|(field, value, fspan)| {
                        (
                            field.clone(),
                            self.capture_returns_expr(value, ret_ty, ret_var),
                            *fspan,
                        )
                    })
                    .collect(),
            ),
            ExprKind::ListLit(items) => ExprKind::ListLit(
                items
                    .iter()
                    .map(|item| self.capture_returns_expr(item, ret_ty, ret_var))
                    .collect(),
            ),
            ExprKind::TupleLit(items) => ExprKind::TupleLit(
                items
                    .iter()
                    .map(|item| self.capture_returns_expr(item, ret_ty, ret_var))
                    .collect(),
            ),
            ExprKind::Await(inner) => {
                ExprKind::Await(Box::new(self.capture_returns_expr(inner, ret_ty, ret_var)))
            }
            // Lambda/AsyncLambda/Defer bodies return from
            // themselves, not from this method.
            other => other.clone(),
        };
        Expr { kind, span }
    }
}

// ---------- closure27-e: owned-self shadow rewrite ----------

fn rename_self_block(block: &Block, to: &str) -> Block {
    Block {
        stmts: block
            .stmts
            .iter()
            .map(|stmt| rename_self_stmt(stmt, to))
            .collect(),
        tail: block
            .tail
            .as_ref()
            .map(|tail| Box::new(rename_self_expr(tail, to))),
        span: block.span,
    }
}

fn rename_self_stmt(stmt: &Stmt, to: &str) -> Stmt {
    match stmt {
        Stmt::Let {
            name,
            span,
            mutable,
            ty,
            value,
        } => Stmt::Let {
            name: name.clone(),
            span: *span,
            mutable: *mutable,
            ty: ty.clone(),
            value: rename_self_expr(value, to),
        },
        Stmt::LetTuple {
            names,
            span,
            mutable,
            value,
        } => Stmt::LetTuple {
            names: names.clone(),
            span: *span,
            mutable: *mutable,
            value: rename_self_expr(value, to),
        },
        Stmt::Assign {
            place,
            value,
            span,
            compound,
        } => Stmt::Assign {
            place: rename_self_expr(place, to),
            value: rename_self_expr(value, to),
            span: *span,
            compound: *compound,
        },
        Stmt::Return(value, span) => {
            Stmt::Return(value.as_ref().map(|v| rename_self_expr(v, to)), *span)
        }
        Stmt::If {
            cond,
            then,
            els,
            span,
        } => Stmt::If {
            cond: rename_self_expr(cond, to),
            then: rename_self_block(then, to),
            els: els.as_ref().map(|e| {
                Box::new(match &**e {
                    StmtOrBlock::Block(b) => StmtOrBlock::Block(rename_self_block(b, to)),
                    StmtOrBlock::If(inner) => {
                        StmtOrBlock::If(Box::new(rename_self_stmt(inner, to)))
                    }
                })
            }),
            span: *span,
        },
        Stmt::While {
            is_loop,
            invariants,
            variant,
            cond,
            body,
            span,
            label,
        } => Stmt::While {
            is_loop: *is_loop,
            invariants: invariants.iter().map(|e| rename_self_expr(e, to)).collect(),
            variant: variant.as_ref().map(|e| Box::new(rename_self_expr(e, to))),
            cond: rename_self_expr(cond, to),
            body: rename_self_block(body, to),
            span: *span,
            label: label.clone(),
        },
        Stmt::For {
            name,
            span,
            from,
            to: end,
            inclusive,
            body,
            label,
            invariants,
            variant,
        } => Stmt::For {
            name: name.clone(),
            span: *span,
            from: rename_self_expr(from, to),
            to: rename_self_expr(end, to),
            inclusive: *inclusive,
            body: rename_self_block(body, to),
            label: label.clone(),
            invariants: invariants.iter().map(|e| rename_self_expr(e, to)).collect(),
            variant: variant.as_ref().map(|e| Box::new(rename_self_expr(e, to))),
        },
        Stmt::ForEach {
            name,
            pattern,
            span,
            iter,
            body,
            label,
            invariants,
            variant,
        } => Stmt::ForEach {
            name: name.clone(),
            pattern: pattern.clone(),
            span: *span,
            iter: rename_self_expr(iter, to),
            body: rename_self_block(body, to),
            label: label.clone(),
            invariants: invariants.iter().map(|e| rename_self_expr(e, to)).collect(),
            variant: variant.as_ref().map(|e| Box::new(rename_self_expr(e, to))),
        },
        Stmt::Expr(e) => Stmt::Expr(rename_self_expr(e, to)),
        // LocalFn has its own scope; formatter-only forms
        // are desugared before instrumentation.
        other => other.clone(),
    }
}

fn rename_self_expr(e: &Expr, to: &str) -> Expr {
    let span = e.span;
    let kind = match &e.kind {
        ExprKind::Name(name) if name == "self" => ExprKind::Name(to.to_string()),
        ExprKind::Unary(op, inner) => ExprKind::Unary(*op, Box::new(rename_self_expr(inner, to))),
        ExprKind::Binary(op, a, b) => ExprKind::Binary(
            *op,
            Box::new(rename_self_expr(a, to)),
            Box::new(rename_self_expr(b, to)),
        ),
        ExprKind::Call(callee, args) => ExprKind::Call(
            Box::new(rename_self_expr(callee, to)),
            args.iter().map(|a| rename_self_expr(a, to)).collect(),
        ),
        ExprKind::GenericCall(name, type_args, args) => ExprKind::GenericCall(
            name.clone(),
            type_args.clone(),
            args.iter().map(|a| rename_self_expr(a, to)).collect(),
        ),
        ExprKind::Field(base, field) => {
            ExprKind::Field(Box::new(rename_self_expr(base, to)), field.clone())
        }
        ExprKind::Index(base, index) => ExprKind::Index(
            Box::new(rename_self_expr(base, to)),
            Box::new(rename_self_expr(index, to)),
        ),
        ExprKind::StructLit(name, fields) => ExprKind::StructLit(
            name.clone(),
            fields
                .iter()
                .map(|(field, value, fspan)| (field.clone(), rename_self_expr(value, to), *fspan))
                .collect(),
        ),
        ExprKind::ListLit(items) => ExprKind::ListLit(
            items
                .iter()
                .map(|item| rename_self_expr(item, to))
                .collect(),
        ),
        ExprKind::TupleLit(items) => ExprKind::TupleLit(
            items
                .iter()
                .map(|item| rename_self_expr(item, to))
                .collect(),
        ),
        ExprKind::Try(inner) => ExprKind::Try(Box::new(rename_self_expr(inner, to))),
        ExprKind::Await(inner) => ExprKind::Await(Box::new(rename_self_expr(inner, to))),
        ExprKind::Yield(inner) => ExprKind::Yield(Box::new(rename_self_expr(inner, to))),
        ExprKind::Match(scrut, arms) => ExprKind::Match(
            Box::new(rename_self_expr(scrut, to)),
            arms.iter()
                .map(|arm| Arm {
                    pattern: arm.pattern.clone(),
                    guard: arm.guard.as_ref().map(|g| rename_self_expr(g, to)),
                    body: match &arm.body {
                        ArmBody::Expr(body) => ArmBody::Expr(rename_self_expr(body, to)),
                        ArmBody::Block(block) => ArmBody::Block(rename_self_block(block, to)),
                    },
                    span: arm.span,
                })
                .collect(),
        ),
        ExprKind::Block(block) => ExprKind::Block(rename_self_block(block, to)),
        ExprKind::If(cond, then, els) => ExprKind::If(
            Box::new(rename_self_expr(cond, to)),
            rename_self_block(then, to),
            rename_self_block(els, to),
        ),
        ExprKind::Guard { cond, els } => ExprKind::Guard {
            cond: Box::new(rename_self_expr(cond, to)),
            els: rename_self_block(els, to),
        },
        ExprKind::Defer(block) => ExprKind::Defer(rename_self_block(block, to)),
        ExprKind::Lambda { params, ret, body } => {
            if params.iter().any(|(name, _, _)| name == "self") {
                e.kind.clone()
            } else {
                ExprKind::Lambda {
                    params: params.clone(),
                    ret: ret.clone(),
                    body: Box::new(rename_self_expr(body, to)),
                }
            }
        }
        ExprKind::AsyncLambda { params, ret, body } => {
            if params.iter().any(|(name, _, _)| name == "self") {
                e.kind.clone()
            } else {
                ExprKind::AsyncLambda {
                    params: params.clone(),
                    ret: ret.clone(),
                    body: Box::new(rename_self_expr(body, to)),
                }
            }
        }
        other => other.clone(),
    };
    Expr { kind, span }
}

/// Instrument a checked program for trace/profile (`Mode::Trace`)
/// or the debugger (`Mode::Debug`). With `root_only`, only
/// functions from the root file (span line below `line_offset`)
/// are wrapped. `only` restricts wrapping to named functions.
pub fn instrument(
    prog: &Program,
    mode: Mode,
    root_only: bool,
    line_offset: usize,
    only: Option<&HashSet<String>>,
) -> Instrumented {
    // Collision-free helper prefix.
    let dump = format!("{prog:?}");
    let mut prefix = "__yev_dbg_".to_string();
    let mut n = 2;
    while dump.contains(&prefix) {
        prefix = format!("__yev_dbg{n}_");
        n += 1;
    }
    let mut fns: HashMap<String, (Vec<TypeExpr>, TypeExpr, bool, bool)> = HashMap::new();
    let mut structs: HashMap<String, Vec<(String, TypeExpr)>> = HashMap::new();
    let mut generic_structs: HashMap<String, (Vec<String>, Vec<(String, TypeExpr)>)> =
        HashMap::new();
    let mut enums: HashMap<String, (Vec<String>, Vec<(String, Vec<TypeExpr>)>)> = HashMap::new();
    let mut classes: HashSet<String> = HashSet::new();
    let mut owned_self_methods: HashSet<String> = HashSet::new();
    for item in &prog.items {
        match item {
            Item::Fn(f) => {
                fns.insert(
                    f.name.clone(),
                    (
                        f.params.iter().map(|(_, t, _)| t.clone()).collect(),
                        f.ret.clone(),
                        !f.type_params.is_empty(),
                        f.is_async,
                    ),
                );
            }
            Item::Struct(s) if s.type_params.is_empty() => {
                structs.insert(
                    s.name.clone(),
                    s.fields
                        .iter()
                        .map(|(n, t, _)| (n.clone(), t.clone()))
                        .collect(),
                );
            }
            Item::Struct(s) => {
                generic_structs.insert(
                    s.name.clone(),
                    (
                        s.type_params.clone(),
                        s.fields
                            .iter()
                            .map(|(n, t, _)| (n.clone(), t.clone()))
                            .collect(),
                    ),
                );
            }
            // Closure27-e: class fields join the struct
            // field map so `self.field` renders and is
            // settable like a struct field (inherited
            // fields are not flattened here; debug_render
            // still renders the whole object concretely).
            Item::Class(c) if c.type_params.is_empty() => {
                classes.insert(c.name.clone());
                for method in &c.methods {
                    if method.decl.params.iter().any(|(name, ty, _)| {
                        name == "self" && !matches!(ty, TypeExpr::Ref(_, _, _))
                    }) {
                        owned_self_methods.insert(method.decl.name.clone());
                    }
                }
                structs.entry(c.name.clone()).or_insert_with(|| {
                    c.fields
                        .iter()
                        .filter(|field| !field.name.starts_with('$'))
                        .map(|field| (field.name.clone(), field.ty.clone()))
                        .collect()
                });
            }
            Item::Class(c) => {
                classes.insert(c.name.clone());
                for method in &c.methods {
                    if method.decl.params.iter().any(|(name, ty, _)| {
                        name == "self" && !matches!(ty, TypeExpr::Ref(_, _, _))
                    }) {
                        owned_self_methods.insert(method.decl.name.clone());
                    }
                }
                generic_structs.entry(c.name.clone()).or_insert_with(|| {
                    (
                        c.type_params.iter().map(|(n, _)| n.clone()).collect(),
                        c.fields
                            .iter()
                            .filter(|field| !field.name.starts_with('$'))
                            .map(|field| (field.name.clone(), field.ty.clone()))
                            .collect(),
                    )
                });
            }
            Item::Impl(impl_decl) => {
                for method in &impl_decl.methods {
                    if method.params.iter().any(|(name, ty, _)| {
                        name == "self" && !matches!(ty, TypeExpr::Ref(_, _, _))
                    }) {
                        owned_self_methods.insert(method.name.clone());
                    }
                }
            }
            // A plain class desugars to struct + impl plus
            // this marker; it is still a heap handle.
            Item::Const(decl) if decl.name.starts_with("$class$") => {
                classes.insert(decl.name["$class$".len()..].to_string());
            }
            Item::Enum(e) => {
                enums.insert(
                    e.name.clone(),
                    (
                        e.type_params.clone(),
                        e.variants
                            .iter()
                            .map(|(n, payload, _)| (n.clone(), payload.clone()))
                            .collect(),
                    ),
                );
            }
            _ => {}
        }
    }
    let mut methods: HashMap<(String, String), bool> = HashMap::new();
    for item in &prog.items {
        let (owner, decls): (
            Option<String>,
            Vec<(&String, &Vec<(String, TypeExpr, Span)>)>,
        ) = match item {
            Item::Impl(impl_decl) => (
                Some(impl_decl.type_name.clone()),
                impl_decl
                    .methods
                    .iter()
                    .map(|m| (&m.name, &m.params))
                    .collect(),
            ),
            Item::Class(class_decl) => (
                Some(class_decl.name.clone()),
                class_decl
                    .methods
                    .iter()
                    .map(|m| (&m.decl.name, &m.decl.params))
                    .collect(),
            ),
            Item::Trait(trait_decl) => (
                Some(trait_decl.name.clone()),
                trait_decl
                    .methods
                    .iter()
                    .map(|m| (&m.name, &m.params))
                    .collect(),
            ),
            _ => (None, Vec::new()),
        };
        if let Some(owner) = owner {
            let owner = owner_base(&owner);
            for (name, params) in decls {
                let owned_self = params.first().is_some_and(|(name, ty, _)| {
                    name == "self" && !matches!(ty, TypeExpr::Ref(..))
                });
                methods.insert((owner.clone(), name.clone()), owned_self);
            }
        }
    }
    let mut ctx = Ctx {
        prefix: prefix.clone(),
        mode,
        line_offset,
        fns,
        structs,
        generic_structs,
        enums,
        classes,
        owned_self_methods,
        lines: Vec::new(),
        settable: HashMap::new(),
        generic_params: HashSet::new(),
        methods,
    };
    let mut items: Vec<Item> = Vec::new();
    let mut traced = Vec::new();
    let mut skipped = Vec::new();
    for item in &prog.items {
        // Closure11: coverage instruments method bodies
        // (impl and class methods), not only free
        // functions. Closure16: debug mode does too, in
        // place -- the method keeps its name (call sites
        // dispatch on it, trait impls must), so there is
        // no wrapper and no exit event; the body gets an
        // enter event with rendered arguments, line events
        // with locals, and settable parameter shadows
        // exactly like a free function, and the host
        // reconciles its frame stack from the event stream
        // (a caller line event pops the method frame).
        // Closure17: trace/profile instrument methods in
        // place with enter + deferred exit (see module
        // docs). Abstract methods have empty bodies and
        // contribute no lines.
        {
            let trace = mode == Mode::Trace;
            let instrument_method = |ctx: &mut Ctx,
                                     traced: &mut Vec<String>,
                                     skipped: &mut Vec<String>,
                                     owner: &str,
                                     f: &FnDecl|
             -> Vec<FnDecl> {
                let mut covered = f.clone();
                // Closure27-e generator methods: a lazy
                // generator's producer (`$lazy$<name>`) is
                // instrumented under the generator's name;
                // the wrapper that spawns it is not (it
                // would pause at creation, not production).
                // Eager generators run synchronously and
                // instrument like plain methods.
                let producer = f.name.strip_prefix("$lazy$");
                let display_name = producer.unwrap_or(&f.name);
                let label = format!("{owner}::{display_name}");
                let wanted = only.is_none_or(|set| {
                    set.contains(&label) || set.contains(display_name) || set.contains(&f.name)
                });
                if !wanted || f.name.starts_with("__yev") {
                    return vec![covered];
                }
                let file_idx = f.span.line / line_offset.max(1);
                if root_only && file_idx != 0 {
                    return vec![covered];
                }
                if f.body.stmts.is_empty() && f.body.tail.is_none() {
                    return vec![covered];
                }
                let debug = mode == Mode::Debug;
                // Coverage instruments the body in place.
                // Closure18: debug/trace do too for
                // generic, async, reference-returning and
                // variadic methods -- in-place
                // instrumentation needs no wrapper, so
                // none of those calling conventions has to
                // be reproduced (an async method's
                // enter/line events fire when its body
                // runs, a variadic parameter renders as
                // its list). Closure27-e: generator
                // methods instrument too (see producer
                // note above); only the lazy wrapper is
                // left alone, and it is not skipped -- its
                // producer carries the label.
                if (debug || trace) && f.generator == GeneratorKind::Lazy {
                    if matches!(f.ret, TypeExpr::List(..)) {
                        // A class `lazy generator fn` method
                        // keeps the eager List-accumulating
                        // body (the parser's class form has
                        // no producer thread; its return type
                        // is List<T>), so it instruments like
                        // an eager generator method.
                        covered.generator = GeneratorKind::None;
                    } else {
                        // The wrapper body is already the
                        // channel/spawn wrapper the parser
                        // generated; leaving
                        // GeneratorKind::Lazy set makes
                        // checker/YIR treat that body as a
                        // generator body again and corrupts
                        // the producer thread. The producer
                        // carries the instrumentation.
                        covered.generator = GeneratorKind::None;
                        return vec![covered];
                    }
                }
                if f.name.starts_with("__yev") {
                    return vec![covered];
                }
                let _ = skipped;
                let prefix = ctx.prefix.clone();
                // Generic values render concretely: the
                // method's and owner's type parameters.
                ctx.generic_params = f.type_params.iter().map(|(name, _)| name.clone()).collect();
                if let Some(open) = owner.find('<') {
                    for param in owner[open + 1..].trim_end_matches('>').split(',') {
                        let param = param.trim();
                        if !param.is_empty() {
                            ctx.generic_params.insert(param.to_string());
                        }
                    }
                }
                let classified: Vec<(VarInfo, Shadow)> = f
                    .params
                    .iter()
                    .map(|(name, ty, _)| ctx.param_info(name, ty, Some(owner), debug))
                    .collect();
                let param_vars: Vec<VarInfo> = classified
                    .iter()
                    .filter(|(var, _)| var.name != "$out")
                    .map(|(var, _)| var.clone())
                    .collect();
                let shadowed = |name: &str| {
                    classified
                        .iter()
                        .any(|(var, shadow)| var.name == name && *shadow == Shadow::Copy)
                };
                let mut scope: Vec<Vec<VarInfo>> = vec![param_vars.clone()];
                // Closure27-e producer: keep the parser's
                // `defer $out.close()` as the very first
                // statement and instrument after it, so the
                // consumer observes exhaustion only after
                // the producer's own defers (including the
                // trace exit marker) have run.
                let (producer_head, producer_rest) = if producer.is_some()
                    && matches!(
                        f.body.stmts.first(),
                        Some(Stmt::Expr(e))
                            if matches!(e.kind, ExprKind::Defer(_))
                    ) {
                    (
                        vec![f.body.stmts[0].clone()],
                        Block {
                            stmts: f.body.stmts[1..].to_vec(),
                            tail: f.body.tail.clone(),
                            span: f.body.span,
                        },
                    )
                } else {
                    (Vec::new(), f.body.clone())
                };
                let mut body = if trace {
                    producer_rest
                } else {
                    ctx.instrument_block(&producer_rest, &label, file_idx, &mut scope)
                };
                if trace {
                    // Enter now, exit deferred: defer runs
                    // on early return and tail expression
                    // alike, so every enter pairs with an
                    // exit. Closure27-e: the exit carries
                    // the rendered return value, captured
                    // into a String local at each
                    // return/tail/`?` site (a defer alone
                    // cannot see it).
                    let def_line = f.span.line % line_offset.max(1);
                    let ret_ty = resolve_self_ty(&f.ret, Some(owner));
                    let is_unit = matches!(&ret_ty, TypeExpr::Named(n, _) if n == "Unit");
                    let ret_var = format!("{prefix}ret");
                    if !is_unit {
                        body = ctx.capture_returns_block(&body, &ret_ty, &ret_var);
                    }
                    let mut stmts: Vec<Stmt> = Vec::new();
                    if !is_unit {
                        stmts.push(Stmt::Let {
                            name: ret_var.clone(),
                            span: f.span,
                            mutable: true,
                            ty: Some(named("String", f.span)),
                            value: str_expr(f.span, String::new()),
                        });
                    }
                    stmts.extend(producer_head.iter().cloned());
                    stmts.push(ctx.lock_stmt(f.span));
                    stmts.push(ctx.marker_stmt(
                        f.span,
                        TRACE_MARKER,
                        "enter",
                        &label,
                        def_line,
                        file_idx,
                        &param_vars,
                    ));
                    stmts.push(ctx.unlock_stmt(f.span));
                    let exit_stmt = if is_unit {
                        ctx.marker_stmt(
                            f.span,
                            TRACE_MARKER,
                            "exit",
                            &label,
                            def_line,
                            file_idx,
                            &[],
                        )
                    } else {
                        ctx.marker_parts_stmt(
                            f.span,
                            vec![
                                str_expr(
                                    f.span,
                                    format!(
                                        "{TRACE_MARKER}\texit\t{label}\t{def_line}\t{file_idx}\ttid="
                                    ),
                                ),
                                call(
                                    f.span,
                                    "to_string",
                                    vec![call(f.span, "io_thread_id", Vec::new())],
                                ),
                                str_expr(f.span, "\treturn=".to_string()),
                                // Borrow, do not move: a defer
                                // may not move a scope local.
                                call(
                                    f.span,
                                    &format!("{prefix}esc"),
                                    vec![ref_expr(
                                        f.span,
                                        name_expr(f.span, &ret_var),
                                    )],
                                ),
                            ],
                        )
                    };
                    let defer_span = Span::new(f.span.line, f.span.col + 3000);
                    stmts.push(Stmt::Expr(expr(
                        defer_span,
                        ExprKind::Defer(Block {
                            stmts: vec![ctx.lock_stmt(f.span), exit_stmt, ctx.unlock_stmt(f.span)],
                            tail: None,
                            span: defer_span,
                        }),
                    )));
                    stmts.extend(body.stmts);
                    body.stmts = stmts;
                    traced.push(label.clone());
                }
                if debug {
                    covered.params = f
                        .params
                        .iter()
                        .map(|(name, ty, pspan)| {
                            if shadowed(name) {
                                (format!("{prefix}param_{name}"), ty.clone(), *pspan)
                            } else {
                                (name.clone(), ty.clone(), *pspan)
                            }
                        })
                        .collect();
                    let def_line = f.span.line % line_offset.max(1);
                    let mut stmts: Vec<Stmt> = classified
                        .iter()
                        .filter(|(_, shadow)| *shadow != Shadow::None)
                        .map(|(var, shadow)| Stmt::Let {
                            name: if *shadow == Shadow::SelfCopy {
                                format!("{prefix}self")
                            } else {
                                var.name.clone()
                            },
                            span: f.span,
                            mutable: true,
                            ty: var.ty.clone(),
                            value: shadow_copy_expr(
                                f.span,
                                name_expr(
                                    f.span,
                                    &if *shadow == Shadow::SelfCopy {
                                        "self".to_string()
                                    } else {
                                        format!("{prefix}param_{}", var.name)
                                    },
                                ),
                                &var.ty,
                            ),
                        })
                        .collect();
                    if classified
                        .iter()
                        .any(|(_, shadow)| *shadow == Shadow::SelfCopy)
                    {
                        body = rename_self_block(&body, &format!("{prefix}self"));
                    }
                    stmts.push(ctx.lock_stmt(f.span));
                    stmts.push(ctx.marker_stmt(
                        f.span,
                        TRACE_MARKER,
                        "enter",
                        &label,
                        def_line,
                        file_idx,
                        &param_vars,
                    ));
                    let settable = ctx.settable_vars(std::slice::from_ref(&param_vars));
                    if !settable.is_empty() {
                        let entry = ctx
                            .settable
                            .entry((file_idx, label.clone(), def_line))
                            .or_default();
                        for v in &settable {
                            let kind = match &v.ty {
                                Some(TypeExpr::Named(n, _)) if n == "Int" => "int",
                                Some(TypeExpr::Named(n, _)) if n == "Bool" => "bool",
                                Some(TypeExpr::Named(n, _)) if n == "Float" => "float",
                                _ => "string",
                            };
                            let pair = (v.name.clone(), kind.to_string());
                            if !entry.contains(&pair) {
                                entry.push(pair);
                            }
                        }
                    }
                    stmts.extend(ctx.wait_stmts(f.span, &settable));
                    stmts.push(ctx.unlock_stmt(f.span));
                    stmts.extend(producer_head.iter().cloned());
                    stmts.extend(body.stmts);
                    body.stmts = stmts;
                    traced.push(label.clone());
                }
                covered.body = body;
                if producer.is_some() {
                    // The producer body is already the plain
                    // Unit producer (yield lowered to
                    // $out.send); keep it a plain method.
                    covered.generator = GeneratorKind::None;
                }
                vec![covered]
            };
            match item {
                Item::Impl(impl_decl) => {
                    let mut covered = impl_decl.clone();
                    covered.methods = impl_decl
                        .methods
                        .iter()
                        .flat_map(|m| {
                            instrument_method(
                                &mut ctx,
                                &mut traced,
                                &mut skipped,
                                &impl_decl.type_name,
                                m,
                            )
                        })
                        .collect();
                    items.push(Item::Impl(covered));
                    continue;
                }
                Item::Class(class_decl) => {
                    let mut covered = class_decl.clone();
                    let mut methods = Vec::new();
                    for method in covered.methods.iter() {
                        if method.is_abstract {
                            methods.push(method.clone());
                        } else {
                            for decl in instrument_method(
                                &mut ctx,
                                &mut traced,
                                &mut skipped,
                                &class_decl.name,
                                &method.decl.clone(),
                            ) {
                                let mut extra = method.clone();
                                extra.decl = decl;
                                methods.push(extra);
                            }
                        }
                    }
                    covered.methods = methods;
                    items.push(Item::Class(covered));
                    continue;
                }
                _ => {}
            }
        }
        let Item::Fn(f) = item else {
            items.push(item.clone());
            continue;
        };
        let wanted = only.is_none_or(|set| {
            set.contains(&f.name)
                || f.name
                    .strip_prefix("$lazy$")
                    .is_some_and(|display| set.contains(display))
        });
        let in_root = !root_only || f.span.line < line_offset;
        if !wanted || !in_root {
            items.push(item.clone());
            continue;
        }
        if mode == Mode::Coverage {
            // In-place body instrumentation (closure16):
            // generic, async and reference-returning
            // bodies cover exactly like plain ones.
            if f.name.starts_with("__yev") {
                skipped.push(f.name.clone());
                items.push(item.clone());
                continue;
            }
            let file_idx = f.span.line / line_offset.max(1);
            let param_vars: Vec<VarInfo> = f
                .params
                .iter()
                .map(|(name, ty, _)| VarInfo {
                    name: name.clone(),
                    ty: Some(ty.clone()),
                    mutable: false,
                    place: None,
                    moved: false,
                })
                .collect();
            ctx.generic_params = f.type_params.iter().map(|(name, _)| name.clone()).collect();
            let mut covered = f.clone();
            let mut scope: Vec<Vec<VarInfo>> = vec![param_vars];
            covered.body = ctx.instrument_block(&f.body, &f.name, file_idx, &mut scope);
            items.push(Item::Fn(covered));
            traced.push(f.name.clone());
            continue;
        }
        ctx.generic_params = f.type_params.iter().map(|(name, _)| name.clone()).collect();
        // Closure27-e generator functions: the lazy
        // wrapper is left alone (its producer carries the
        // label); the producer instruments in place like a
        // method; eager generators wrap like plain
        // functions below (their body already accumulates
        // a List).
        if f.generator == GeneratorKind::Lazy {
            // See method wrapper note: body is already
            // the generated channel/spawn wrapper.
            let mut wrapper = f.clone();
            wrapper.generator = GeneratorKind::None;
            items.push(Item::Fn(wrapper));
            continue;
        }
        if let Some(display_name) = f.name.strip_prefix("$lazy$") {
            let label = display_name.to_string();
            let span = f.span;
            let file_idx = span.line / line_offset.max(1);
            let def_line = span.line % line_offset.max(1);
            let debug = mode == Mode::Debug;
            let classified: Vec<(VarInfo, Shadow)> = f
                .params
                .iter()
                .map(|(name, ty, _)| ctx.param_info(name, ty, None, debug))
                .collect();
            let param_vars: Vec<VarInfo> = classified
                .iter()
                .filter(|(var, _)| var.name != "$out")
                .map(|(var, _)| var.clone())
                .collect();
            let mut covered = f.clone();
            covered.generator = GeneratorKind::None;
            // Keep `defer $out.close()` first (see method
            // producer note).
            let (producer_head, producer_rest) = if matches!(
                f.body.stmts.first(),
                Some(Stmt::Expr(e))
                    if matches!(e.kind, ExprKind::Defer(_))
            ) {
                (
                    vec![f.body.stmts[0].clone()],
                    Block {
                        stmts: f.body.stmts[1..].to_vec(),
                        tail: f.body.tail.clone(),
                        span: f.body.span,
                    },
                )
            } else {
                (Vec::new(), f.body.clone())
            };
            if debug {
                covered.params = f
                    .params
                    .iter()
                    .map(|(name, ty, pspan)| {
                        if classified
                            .iter()
                            .any(|(var, shadow)| var.name == *name && *shadow == Shadow::Copy)
                        {
                            (format!("{prefix}param_{name}"), ty.clone(), *pspan)
                        } else {
                            (name.clone(), ty.clone(), *pspan)
                        }
                    })
                    .collect();
                let mut scope: Vec<Vec<VarInfo>> = vec![param_vars.clone()];
                let mut body = ctx.instrument_block(&producer_rest, &label, file_idx, &mut scope);
                let mut stmts: Vec<Stmt> = classified
                    .iter()
                    .filter(|(_, shadow)| *shadow == Shadow::Copy)
                    .map(|(var, _)| Stmt::Let {
                        name: var.name.clone(),
                        span,
                        mutable: true,
                        ty: var.ty.clone(),
                        value: shadow_copy_expr(
                            span,
                            name_expr(span, &format!("{prefix}param_{}", var.name)),
                            &var.ty,
                        ),
                    })
                    .collect();
                stmts.push(ctx.lock_stmt(span));
                stmts.push(ctx.marker_stmt(
                    span,
                    TRACE_MARKER,
                    "enter",
                    &label,
                    def_line,
                    file_idx,
                    &param_vars,
                ));
                let settable = ctx.settable_vars(std::slice::from_ref(&param_vars));
                if !settable.is_empty() {
                    let entry = ctx
                        .settable
                        .entry((file_idx, label.clone(), def_line))
                        .or_default();
                    for v in &settable {
                        let kind = match &v.ty {
                            Some(TypeExpr::Named(n, _)) if n == "Int" => "int",
                            Some(TypeExpr::Named(n, _)) if n == "Bool" => "bool",
                            Some(TypeExpr::Named(n, _)) if n == "Float" => "float",
                            _ => "string",
                        };
                        let pair = (v.name.clone(), kind.to_string());
                        if !entry.contains(&pair) {
                            entry.push(pair);
                        }
                    }
                }
                stmts.extend(ctx.wait_stmts(span, &settable));
                stmts.push(ctx.unlock_stmt(span));
                stmts.extend(producer_head.iter().cloned());
                stmts.extend(body.stmts);
                body.stmts = stmts;
                covered.body = body;
            } else {
                let mut stmts: Vec<Stmt> = producer_head.to_vec();
                stmts.push(ctx.lock_stmt(span));
                stmts.push(ctx.marker_stmt(
                    span,
                    TRACE_MARKER,
                    "enter",
                    &label,
                    def_line,
                    file_idx,
                    &param_vars,
                ));
                stmts.push(ctx.unlock_stmt(span));
                stmts.push(Stmt::Expr(expr(
                    span,
                    ExprKind::Defer(Block {
                        stmts: vec![
                            ctx.lock_stmt(span),
                            ctx.marker_stmt(
                                span,
                                TRACE_MARKER,
                                "exit",
                                &label,
                                def_line,
                                file_idx,
                                &[],
                            ),
                            ctx.unlock_stmt(span),
                        ],
                        tail: None,
                        span,
                    }),
                )));
                stmts.extend(producer_rest.stmts.iter().cloned());
                covered.body = Block {
                    stmts,
                    tail: producer_rest.tail.clone(),
                    span: f.body.span,
                };
            }
            items.push(Item::Fn(covered));
            traced.push(label);
            continue;
        }
        let orig_name = format!("{prefix}orig_{}", f.name);
        // Closure16: generic and async free functions wrap
        // too. Closure27-e: the wrapper passes its type
        // parameters explicitly to the renamed original,
        // so a type parameter appearing only in the return
        // type wraps like any other. An async wrapper
        // awaits the original. Reference-returning and
        // variadic functions stay skipped: the wrapper
        // cannot reproduce their calling convention.
        if matches!(f.ret, TypeExpr::Ref(..)) || f.name.starts_with("__yev") || f.variadic {
            skipped.push(f.name.clone());
            items.push(item.clone());
            continue;
        }
        let span = f.span;
        let file_idx = span.line / line_offset.max(1);
        let def_line = span.line % line_offset.max(1);
        // Closure11: in debug mode parameters are shadowed
        // by mutable copies (YEV parameters are immutable),
        // so `set <param> <value>` works at the entry and
        // line pauses. Closure27-e: reference parameters
        // classify through param_info (`&mut` struct fields
        // write through; scalar/String references get a
        // shadow copy).
        let debug = mode == Mode::Debug;
        let classified: Vec<(VarInfo, Shadow)> = f
            .params
            .iter()
            .map(|(name, ty, _)| ctx.param_info(name, ty, None, debug))
            .collect();
        let param_vars: Vec<VarInfo> = classified.iter().map(|(var, _)| var.clone()).collect();
        let is_shadowed = |name: &str| {
            classified
                .iter()
                .any(|(var, shadow)| var.name == name && *shadow == Shadow::Copy)
        };
        let shadow_params = |f: &FnDecl| -> Vec<(String, TypeExpr, Span)> {
            f.params
                .iter()
                .map(|(name, ty, pspan)| {
                    if is_shadowed(name) {
                        (format!("{prefix}param_{name}"), ty.clone(), *pspan)
                    } else {
                        (name.clone(), ty.clone(), *pspan)
                    }
                })
                .collect()
        };
        let shadow_decls = |_f: &FnDecl| -> Vec<Stmt> {
            if !debug {
                return Vec::new();
            }
            classified
                .iter()
                .filter(|(_, shadow)| *shadow == Shadow::Copy)
                .map(|(var, _)| Stmt::Let {
                    name: var.name.clone(),
                    span,
                    mutable: true,
                    ty: var.ty.clone(),
                    value: shadow_copy_expr(
                        span,
                        name_expr(span, &format!("{prefix}param_{}", var.name)),
                        &var.ty,
                    ),
                })
                .collect()
        };

        // Original body, line-instrumented in debug mode.
        let mut orig = f.clone();
        orig.name = orig_name.clone();
        // An eager generator's body already accumulates a
        // List; the renamed original is a plain function.
        orig.generator = GeneratorKind::None;
        if debug {
            orig.params = shadow_params(f);
            let mut scope: Vec<Vec<VarInfo>> = vec![param_vars.clone()];
            let mut body = ctx.instrument_block(&f.body, &f.name, file_idx, &mut scope);
            let mut stmts = shadow_decls(f);
            stmts.extend(body.stmts);
            body.stmts = stmts;
            orig.body = body;
        }
        items.push(Item::Fn(orig));

        // Wrapper: enter event (+wait), call, exit event (+wait).
        let mut stmts: Vec<Stmt> = shadow_decls(f);
        stmts.push(ctx.lock_stmt(span));
        stmts.push(ctx.marker_stmt(
            span,
            TRACE_MARKER,
            "enter",
            &f.name,
            def_line,
            file_idx,
            &param_vars,
        ));
        if debug {
            let settable = ctx.settable_vars(std::slice::from_ref(&param_vars));
            if !settable.is_empty() {
                let entry = ctx
                    .settable
                    .entry((file_idx, f.name.clone(), def_line))
                    .or_default();
                for v in &settable {
                    let kind = match &v.ty {
                        Some(TypeExpr::Named(n, _)) if n == "Int" => "int",
                        Some(TypeExpr::Named(n, _)) if n == "Bool" => "bool",
                        Some(TypeExpr::Named(n, _)) if n == "Float" => "float",
                        _ => "string",
                    };
                    let pair = (v.name.clone(), kind.to_string());
                    if !entry.contains(&pair) {
                        entry.push(pair);
                    }
                }
            }
            stmts.extend(ctx.wait_stmts(span, &settable));
        }
        stmts.push(ctx.unlock_stmt(span));
        let args: Vec<Expr> = f
            .params
            .iter()
            .map(|(name, ty, _)| match ty {
                // A shadow-copied scalar/String reference
                // parameter: pass a reference to the shadow
                // so the original sees `set` at the entry
                // pause (the caller's variable is not
                // written through; see param_info).
                TypeExpr::Ref(mutable_ref, _, _) if is_shadowed(name) => expr(
                    span,
                    ExprKind::Unary(
                        if *mutable_ref {
                            UnOp::RefMut
                        } else {
                            UnOp::Ref
                        },
                        Box::new(name_expr(span, name)),
                    ),
                ),
                _ => name_expr(span, name),
            })
            .collect();
        let result_name = format!("{prefix}result");
        // Closure27-e: explicit type arguments, so a
        // return-only type parameter is supplied by the
        // wrapper's instantiation instead of inferred.
        let call_expr = if f.type_params.is_empty() {
            call(span, &orig_name, args)
        } else {
            expr(
                span,
                ExprKind::GenericCall(
                    orig_name.clone(),
                    f.type_params
                        .iter()
                        .map(|(name, _)| named(name, span))
                        .collect(),
                    args,
                ),
            )
        };
        stmts.push(Stmt::Let {
            name: result_name.clone(),
            span,
            mutable: false,
            ty: None,
            // Closure16: an async wrapper awaits the
            // original; enter/exit bracket the await.
            value: if f.is_async {
                expr(span, ExprKind::Await(Box::new(call_expr)))
            } else {
                call_expr
            },
        });
        let is_unit = matches!(&f.ret, TypeExpr::Named(n, _) if n == "Unit");
        let exit_vars: Vec<VarInfo> = if is_unit {
            Vec::new()
        } else {
            vec![VarInfo {
                name: "return".to_string(),
                ty: Some(f.ret.clone()),
                mutable: false,
                place: None,
                moved: false,
            }]
        };
        // The exit marker renders a variable named `return`; bind
        // it by rendering the result variable under that label.
        let mut exit_parts = vec![
            str_expr(
                span,
                format!(
                    "{TRACE_MARKER}\texit\t{}\t{def_line}\t{file_idx}\ttid=",
                    f.name
                ),
            ),
            call(
                span,
                "to_string",
                vec![call(span, "io_thread_id", Vec::new())],
            ),
        ];
        if !is_unit {
            exit_parts.push(str_expr(span, "\treturn=".into()));
            exit_parts.push(ctx.render(span, name_expr(span, &result_name), &f.ret, false));
        }
        let _ = exit_vars;
        stmts.push(ctx.lock_stmt(span));
        stmts.push(ctx.marker_parts_stmt(span, exit_parts));
        if mode == Mode::Debug {
            stmts.extend(ctx.wait_stmts(span, &[]));
        }
        stmts.push(ctx.unlock_stmt(span));
        stmts.push(Stmt::Return(Some(name_expr(span, &result_name)), span));
        items.push(Item::Fn(FnDecl {
            annotations: Vec::new(),
            // Defaults stay on the wrapper (closure16), so
            // a caller omitting an argument still works;
            // the wrapper passes every parameter explicitly
            // to the original.
            defaults: f.defaults.clone(),
            variadic: false,
            is_pure: false,
            is_inline: false,
            is_noinline: false,
            is_tailrec: false,
            is_static: false,
            requires: Vec::new(),
            ensures: Vec::new(),
            generator: GeneratorKind::None,
            vis: None,
            is_final: false,
            is_override: false,
            params: shadow_params(f),
            body: Block {
                stmts,
                tail: None,
                span,
            },
            ..f.clone()
        }));
        traced.push(f.name.clone());
    }
    // Helpers first: the event-lock static channel must
    // initialize before any user thread can emit an event
    // (a lazy-generator producer thread is spawned from
    // user code and locks immediately).
    let mut with_helpers = parse_helpers(&prefix);
    with_helpers.extend(items);
    let items = with_helpers;
    let mut lines = ctx.lines;
    lines.sort();
    lines.dedup();
    Instrumented {
        prog: Program {
            items,
            meta_expanded: false,
        },
        traced,
        skipped,
        lines,
        settable: ctx.settable,
    }
}

// ---------- host side: event parsing ----------

#[derive(Debug, Clone, PartialEq)]
pub enum EventKind {
    Enter,
    Line,
    Exit,
}

#[derive(Debug, Clone)]
pub struct Event {
    pub kind: EventKind,
    pub fn_name: String,
    pub line: usize,
    pub file_idx: usize,
    /// OS thread id (gettid) of the emitting thread
    /// (closure27-e); 1 for markers without one.
    pub thread_id: i64,
    pub vars: Vec<(String, String)>,
}

pub fn unescape(s: &str) -> String {
    let mut out = String::with_capacity(s.len());
    let mut chars = s.chars();
    while let Some(c) = chars.next() {
        if c == '\\' {
            match chars.next() {
                Some('n') => out.push('\n'),
                Some('t') => out.push('\t'),
                Some('r') => out.push('\r'),
                Some('\\') => out.push('\\'),
                Some(other) => {
                    out.push('\\');
                    out.push(other);
                }
                None => out.push('\\'),
            }
        } else {
            out.push(c);
        }
    }
    out
}

/// Parse one marker line; `None` for ordinary program output.
pub fn parse_event(line: &str) -> Option<Event> {
    let rest = line
        .strip_prefix(TRACE_MARKER)
        .or_else(|| line.strip_prefix(LINE_MARKER))?;
    let rest = rest.strip_prefix('\t')?;
    let mut parts = rest.split('\t');
    let kind = match parts.next()? {
        "enter" => EventKind::Enter,
        "line" => EventKind::Line,
        "exit" => EventKind::Exit,
        _ => return None,
    };
    let fn_name = parts.next()?.to_string();
    let line_no: usize = parts.next()?.parse().ok()?;
    let file_idx: usize = parts.next()?.parse().ok()?;
    let mut thread_id = 1i64;
    let mut vars = Vec::new();
    for part in parts {
        let Some((k, v)) = part.split_once('=') else {
            continue;
        };
        if k == "tid" {
            thread_id = v.parse().unwrap_or(1);
        } else {
            vars.push((k.to_string(), unescape(v)));
        }
    }
    Some(Event {
        kind,
        fn_name,
        line: line_no,
        file_idx,
        thread_id,
        vars,
    })
}

// ---------- host side: REPL session ----------

pub struct SessionInfo {
    pub label: String,
    pub files: Vec<String>,
    pub source: Vec<String>,
    pub traced: Vec<String>,
    pub skipped: Vec<String>,
    pub initial_breaks: Vec<String>,
    pub lines: Vec<(usize, String, usize)>,
    pub settable: HashMap<(usize, String, usize), Vec<(String, String)>>,
}

#[derive(Clone)]
struct Breakpoint {
    id: usize,
    fn_name: Option<String>,
    line: Option<(usize, usize)>,                // (file_idx, line)
    condition: Option<(String, String, String)>, // var, op, value
    enabled: bool,
    ignore: usize,
    hits: usize,
}

impl Breakpoint {
    fn describe(&self, files: &[String]) -> String {
        let loc = match (&self.fn_name, &self.line) {
            (Some(f), _) => format!("fn {f}"),
            (None, Some((file, line))) => format!(
                "{}:{line}",
                files.get(*file).map(|s| s.as_str()).unwrap_or("?")
            ),
            _ => "?".to_string(),
        };
        let cond = match &self.condition {
            Some((v, op, val)) => format!(" if {v} {op} {val}"),
            None => String::new(),
        };
        format!(
            "  #{} {loc}{cond} hits={} {}{}",
            self.id,
            self.hits,
            if self.enabled { "enabled" } else { "disabled" },
            if self.ignore > 0 {
                format!(" ignore={}", self.ignore)
            } else {
                String::new()
            }
        )
    }
}

#[derive(Clone, Copy, PartialEq)]
enum RunMode {
    Continue,
    Step,
    /// Pause at the next line event on this thread at
    /// depth <= this, or on exit from this depth.
    Next(i64, usize),
    /// Pause on exit from this depth on this thread
    /// (return value shown).
    Finish(i64, usize),
    Initial,
}

struct Frame {
    id: usize,
    thread_id: i64,
    name: String,
    file_idx: usize,
    // Definition line from the enter marker, kept on
    // the frame record for stack rendering.
    #[allow(dead_code)]
    def_line: usize,
    cur_line: usize,
    args: Vec<(String, String)>,
    locals: Vec<(String, String)>,
    return_value: Option<String>,
}

/// Apply one event to the host frame stack, returning
/// (depth on the event's thread, entered_inferred).
/// Frames carry their OS thread id (closure27-e), so
/// reconciliation only ever pops frames of the event's
/// own thread. Free functions emit
/// enter/exit pairs; methods emit enter + line events
/// with no exit (closure16, in-place instrumentation),
/// so a line event naming a function that is not the top
/// frame reconciles: if that function is deeper in the
/// stack, the frames above it (methods that returned)
/// pop; otherwise an inferred frame pushes (a method
/// whose enter was not the event being applied, e.g.
/// the first line after stepping in). Recursive methods
/// share one frame name, so their depth is the outer
/// call's -- named honestly in the docs; locals still
/// track the innermost execution.
fn thread_depth(stack: &[Frame], thread_id: i64) -> usize {
    stack.iter().filter(|f| f.thread_id == thread_id).count()
}

fn thread_top_idx(stack: &[Frame], thread_id: i64) -> Option<usize> {
    stack.iter().rposition(|f| f.thread_id == thread_id)
}

fn thread_frame_indices(stack: &[Frame], thread_id: i64) -> Vec<usize> {
    stack
        .iter()
        .enumerate()
        .filter(|(_, f)| f.thread_id == thread_id)
        .map(|(i, _)| i)
        .collect()
}

/// Remove the exiting frame of `ev`'s thread (the top
/// frame of that thread with that name), leaving other
/// threads' frames untouched.
fn pop_exit_frame(stack: &mut Vec<Frame>, thread_id: i64, fn_name: &str) {
    if let Some(pos) = stack
        .iter()
        .rposition(|f| f.thread_id == thread_id && f.name == fn_name)
    {
        stack.remove(pos);
    }
}

fn apply_event(stack: &mut Vec<Frame>, next_frame_id: &mut usize, ev: &Event) -> (usize, bool) {
    let mut entered_inferred = false;
    match ev.kind {
        EventKind::Enter => {
            stack.push(Frame {
                id: *next_frame_id,
                thread_id: ev.thread_id,
                name: ev.fn_name.clone(),
                file_idx: ev.file_idx,
                def_line: ev.line,
                cur_line: ev.line,
                args: ev.vars.clone(),
                locals: Vec::new(),
                return_value: None,
            });
            *next_frame_id += 1;
        }
        EventKind::Line => {
            let top_matches =
                thread_top_idx(stack, ev.thread_id).is_some_and(|i| stack[i].name == ev.fn_name);
            if !top_matches {
                if let Some(pos) = stack
                    .iter()
                    .rposition(|f| f.thread_id == ev.thread_id && f.name == ev.fn_name)
                {
                    // Methods of this thread that returned
                    // pop; other threads keep their frames.
                    let mut index = 0usize;
                    stack.retain(|f| {
                        let keep = f.thread_id != ev.thread_id || index <= pos;
                        index += 1;
                        keep
                    });
                } else {
                    stack.push(Frame {
                        id: *next_frame_id,
                        thread_id: ev.thread_id,
                        name: ev.fn_name.clone(),
                        file_idx: ev.file_idx,
                        def_line: ev.line,
                        cur_line: ev.line,
                        args: Vec::new(),
                        locals: Vec::new(),
                        return_value: None,
                    });
                    *next_frame_id += 1;
                    entered_inferred = true;
                }
            }
            if let Some(i) = thread_top_idx(stack, ev.thread_id) {
                stack[i].cur_line = ev.line;
                stack[i].locals = ev.vars.clone();
            }
        }
        EventKind::Exit => {
            let top_matches =
                thread_top_idx(stack, ev.thread_id).is_some_and(|i| stack[i].name == ev.fn_name);
            if !top_matches {
                if let Some(pos) = stack
                    .iter()
                    .rposition(|f| f.thread_id == ev.thread_id && f.name == ev.fn_name)
                {
                    let mut index = 0usize;
                    stack.retain(|f| {
                        let keep = f.thread_id != ev.thread_id || index <= pos;
                        index += 1;
                        keep
                    });
                }
            }
            let ret = ev
                .vars
                .iter()
                .find(|(n, _)| n == "return")
                .map(|(_, v)| v.clone());
            if let Some(i) = thread_top_idx(stack, ev.thread_id) {
                if stack[i].name == ev.fn_name {
                    stack[i].return_value = ret;
                }
            }
        }
    }
    (thread_depth(stack, ev.thread_id), entered_inferred)
}

fn eval_condition(cond: &(String, String, String), vars: &[(String, String)]) -> bool {
    let (var, op, want) = cond;
    let Some((_, got)) = vars.iter().find(|(n, _)| n == var) else {
        return false;
    };
    let got = got.trim_matches('"');
    if let (Ok(a), Ok(b)) = (got.parse::<f64>(), want.parse::<f64>()) {
        return match op.as_str() {
            "==" => a == b,
            "!=" => a != b,
            "<" => a < b,
            "<=" => a <= b,
            ">" => a > b,
            ">=" => a >= b,
            _ => false,
        };
    }
    match op.as_str() {
        "==" => got == want,
        "!=" => got != want,
        "<" => got < want.as_str(),
        "<=" => got <= want.as_str(),
        ">" => got > want.as_str(),
        ">=" => got >= want.as_str(),
        _ => false,
    }
}

fn fmt_vars(vars: &[(String, String)]) -> String {
    vars.iter()
        .map(|(n, v)| format!("{n}={v}"))
        .collect::<Vec<_>>()
        .join(", ")
}

// ---- closure stage 8: print expressions ----
// `print <expr>` evaluates over the frame's rendered variables:
// arithmetic, comparison, logic, string concatenation, struct
// field access (`p.x` on `Point{x=1, y=2}`), list/tuple indexing
// (`xs[0]`), `.len` on lists/strings. This is host-side
// evaluation of the snapshot the instrumentation already
// rendered -- no code runs in the debuggee, and a value that
// rendered as `<Type>`/`?` is an error here, never a guess.

#[derive(Clone, Debug, PartialEq)]
enum DbgValue {
    Num(f64),
    Str(String),
    Bool(bool),
    Raw(String),
}

impl DbgValue {
    fn display(&self) -> String {
        match self {
            DbgValue::Num(n) => {
                if n.fract() == 0.0 && n.abs() < 9.0e15 {
                    format!("{}", *n as i64)
                } else {
                    format!("{n}")
                }
            }
            DbgValue::Str(s) => format!("\"{s}\""),
            DbgValue::Bool(b) => b.to_string(),
            DbgValue::Raw(r) => r.clone(),
        }
    }
    fn as_num(&self) -> Result<f64, String> {
        match self {
            DbgValue::Num(n) => Ok(*n),
            other => Err(format!("`{}` is not a number", other.display())),
        }
    }
    fn as_bool(&self) -> Result<bool, String> {
        match self {
            DbgValue::Bool(b) => Ok(*b),
            other => Err(format!("`{}` is not a Bool", other.display())),
        }
    }
}

fn dbg_parse_rendered(text: &str) -> DbgValue {
    let t = text.trim();
    if t == "true" {
        return DbgValue::Bool(true);
    }
    if t == "false" {
        return DbgValue::Bool(false);
    }
    if t.len() >= 2 && t.starts_with('"') && t.ends_with('"') {
        let inner = &t[1..t.len() - 1];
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
        return DbgValue::Str(out);
    }
    if let Ok(n) = t.parse::<f64>() {
        return DbgValue::Num(n);
    }
    DbgValue::Raw(t.to_string())
}

/// Split a rendered compound's top-level comma-separated parts,
/// respecting strings and nested brackets.
fn dbg_split_top(text: &str) -> Vec<String> {
    let mut parts = Vec::new();
    let mut depth = 0i32;
    let mut in_str = false;
    let mut start = 0usize;
    let bytes = text.as_bytes();
    let mut i = 0usize;
    while i < bytes.len() {
        match bytes[i] {
            b'"' => in_str = !in_str,
            b'\\' if in_str => i += 1,
            b'[' | b'(' | b'{' if !in_str => depth += 1,
            b']' | b')' | b'}' if !in_str => depth -= 1,
            b',' if !in_str && depth == 0 => {
                parts.push(text[start..i].trim().to_string());
                start = i + 1;
            }
            _ => {}
        }
        i += 1;
    }
    let last = text[start..].trim().to_string();
    if !last.is_empty() {
        parts.push(last);
    }
    parts
}

struct DbgExprParser<'a> {
    text: &'a str,
    pos: usize,
    vars: &'a [(String, String)],
}

impl<'a> DbgExprParser<'a> {
    fn skip_ws(&mut self) {
        while self.pos < self.text.len() && self.text.as_bytes()[self.pos] == b' ' {
            self.pos += 1;
        }
    }
    fn eat(&mut self, tok: &str) -> bool {
        self.skip_ws();
        if self.text[self.pos..].starts_with(tok) {
            self.pos += tok.len();
            true
        } else {
            false
        }
    }
    fn parse_expr(&mut self) -> Result<DbgValue, String> {
        self.parse_or()
    }
    fn parse_or(&mut self) -> Result<DbgValue, String> {
        let mut left = self.parse_and()?;
        while self.eat("||") {
            let right = self.parse_and()?;
            left = DbgValue::Bool(left.as_bool()? || right.as_bool()?);
        }
        Ok(left)
    }
    fn parse_and(&mut self) -> Result<DbgValue, String> {
        let mut left = self.parse_cmp()?;
        while self.eat("&&") {
            let right = self.parse_cmp()?;
            left = DbgValue::Bool(left.as_bool()? && right.as_bool()?);
        }
        Ok(left)
    }
    fn parse_cmp(&mut self) -> Result<DbgValue, String> {
        let left = self.parse_add()?;
        for op in ["==", "!=", "<=", ">=", "<", ">"] {
            if self.eat(op) {
                let right = self.parse_add()?;
                let result = match (&left, &right) {
                    (DbgValue::Num(a), DbgValue::Num(b)) => match op {
                        "==" => a == b,
                        "!=" => a != b,
                        "<" => a < b,
                        "<=" => a <= b,
                        ">" => a > b,
                        _ => a >= b,
                    },
                    (DbgValue::Str(a), DbgValue::Str(b)) => match op {
                        "==" => a == b,
                        "!=" => a != b,
                        "<" => a < b,
                        "<=" => a <= b,
                        ">" => a > b,
                        _ => a >= b,
                    },
                    (DbgValue::Bool(a), DbgValue::Bool(b)) => match op {
                        "==" => a == b,
                        "!=" => a != b,
                        _ => return Err(format!("cannot order Bool with {op}")),
                    },
                    _ => {
                        return Err(format!(
                            "cannot compare {} with {}",
                            left.display(),
                            right.display()
                        ))
                    }
                };
                return Ok(DbgValue::Bool(result));
            }
        }
        Ok(left)
    }
    fn parse_add(&mut self) -> Result<DbgValue, String> {
        let mut left = self.parse_mul()?;
        loop {
            if self.eat("+") {
                let right = self.parse_mul()?;
                left = match (&left, &right) {
                    (DbgValue::Str(a), DbgValue::Str(b)) => DbgValue::Str(format!("{a}{b}")),
                    _ => DbgValue::Num(left.as_num()? + right.as_num()?),
                };
            } else if self.eat("-") {
                let right = self.parse_mul()?;
                left = DbgValue::Num(left.as_num()? - right.as_num()?);
            } else {
                return Ok(left);
            }
        }
    }
    fn parse_mul(&mut self) -> Result<DbgValue, String> {
        let mut left = self.parse_unary()?;
        loop {
            if self.eat("*") {
                let right = self.parse_unary()?;
                left = DbgValue::Num(left.as_num()? * right.as_num()?);
            } else if self.eat("/") {
                let right = self.parse_unary()?;
                let divisor = right.as_num()?;
                if divisor == 0.0 {
                    return Err("division by zero".to_string());
                }
                left = DbgValue::Num(left.as_num()? / divisor);
            } else if self.eat("%") {
                let right = self.parse_unary()?;
                let divisor = right.as_num()?;
                if divisor == 0.0 {
                    return Err("modulo by zero".to_string());
                }
                left = DbgValue::Num(left.as_num()? % divisor);
            } else {
                return Ok(left);
            }
        }
    }
    fn parse_unary(&mut self) -> Result<DbgValue, String> {
        if self.eat("-") {
            let value = self.parse_unary()?;
            return Ok(DbgValue::Num(-value.as_num()?));
        }
        if self.eat("!") {
            let value = self.parse_unary()?;
            return Ok(DbgValue::Bool(!value.as_bool()?));
        }
        self.parse_postfix()
    }
    fn parse_postfix(&mut self) -> Result<DbgValue, String> {
        let mut value = self.parse_atom()?;
        loop {
            if self.eat(".") {
                self.skip_ws();
                let name = self.parse_ident()?;
                value = dbg_field(&value, &name)?;
            } else if self.eat("[") {
                let index = self.parse_expr()?;
                if !self.eat("]") {
                    return Err("expected `]`".to_string());
                }
                let n = index.as_num()?;
                if n < 0.0 || n.fract() != 0.0 {
                    return Err(format!("bad index {}", index.display()));
                }
                value = dbg_index(&value, n as usize)?;
            } else {
                return Ok(value);
            }
        }
    }
    fn parse_ident(&mut self) -> Result<String, String> {
        self.skip_ws();
        let start = self.pos;
        while self.pos < self.text.len() {
            let c = self.text[self.pos..].chars().next().unwrap();
            if c.is_alphanumeric() || c == '_' {
                self.pos += c.len_utf8();
            } else {
                break;
            }
        }
        if self.pos == start {
            return Err("expected a name".to_string());
        }
        Ok(self.text[start..self.pos].to_string())
    }
    fn parse_atom(&mut self) -> Result<DbgValue, String> {
        self.skip_ws();
        if self.pos >= self.text.len() {
            return Err("unexpected end of expression".to_string());
        }
        let rest = &self.text[self.pos..];
        if rest.starts_with('(') {
            self.pos += 1;
            let value = self.parse_expr()?;
            if !self.eat(")") {
                return Err("expected `)`".to_string());
            }
            return Ok(value);
        }
        if rest.starts_with('"') {
            // Find the closing quote, honouring backslash escapes.
            let bytes = rest.as_bytes();
            let mut i = 1usize;
            while i < bytes.len() {
                if bytes[i] == b'\\' {
                    i += 2;
                } else if bytes[i] == b'"' {
                    break;
                } else {
                    i += 1;
                }
            }
            if i >= bytes.len() {
                return Err("unterminated string".to_string());
            }
            let literal = &rest[..=i];
            self.pos += i + 1;
            return Ok(dbg_parse_rendered(literal));
        }
        let first = rest.chars().next().unwrap();
        if first.is_ascii_digit()
            || (first == '.' && rest.len() > 1 && rest.as_bytes()[1].is_ascii_digit())
        {
            let mut end = 0usize;
            while end < rest.len()
                && matches!(
                    rest.as_bytes()[end],
                    b'0'..=b'9' | b'.' | b'e' | b'E' | b'+' | b'-'
                )
            {
                // Stop a sign that is not part of an exponent.
                if matches!(rest.as_bytes()[end], b'+' | b'-')
                    && !matches!(rest.as_bytes()[end - 1], b'e' | b'E')
                {
                    break;
                }
                end += 1;
            }
            let number = &rest[..end];
            self.pos += end;
            return number
                .parse::<f64>()
                .map(DbgValue::Num)
                .map_err(|_| format!("bad number `{number}`"));
        }
        let name = self.parse_ident()?;
        if name == "true" {
            return Ok(DbgValue::Bool(true));
        }
        if name == "false" {
            return Ok(DbgValue::Bool(false));
        }
        match self.vars.iter().find(|(n, _)| n == &name) {
            Some((_, rendered)) => {
                if rendered == "?" || (rendered.starts_with('<') && rendered.ends_with('>')) {
                    Err(format!(
                        "`{name}` rendered as {rendered} (type not renderable)"
                    ))
                } else {
                    Ok(dbg_parse_rendered(rendered))
                }
            }
            None => Err(format!("no variable `{name}` in this frame")),
        }
    }
}

fn dbg_field(value: &DbgValue, field: &str) -> Result<DbgValue, String> {
    match value {
        DbgValue::Str(s) if field == "len" => Ok(DbgValue::Num(s.chars().count() as f64)),
        DbgValue::Raw(raw) => {
            if field == "len" && raw.starts_with('[') && raw.ends_with(']') {
                let inner = raw[1..raw.len() - 1].trim();
                if inner.is_empty() {
                    return Ok(DbgValue::Num(0.0));
                }
                // Truncated rendering carries its true length.
                if let Some(at) = inner.rfind("len=") {
                    if let Ok(n) = inner[at + 4..].trim().parse::<f64>() {
                        return Ok(DbgValue::Num(n));
                    }
                }
                return Ok(DbgValue::Num(dbg_split_top(inner).len() as f64));
            }
            // Struct rendering: Name{field=value, ...}
            if let Some(open) = raw.find('{') {
                if raw.ends_with('}') {
                    for part in dbg_split_top(&raw[open + 1..raw.len() - 1]) {
                        if let Some(eq) = part.find('=') {
                            if part[..eq].trim() == field {
                                return Ok(dbg_parse_rendered(part[eq + 1..].trim()));
                            }
                        }
                    }
                    return Err(format!("no field `{field}` in {raw}"));
                }
            }
            Err(format!("`{}` has no field `{field}`", value.display()))
        }
        other => Err(format!("`{}` has no field `{field}`", other.display())),
    }
}

fn dbg_index(value: &DbgValue, index: usize) -> Result<DbgValue, String> {
    match value {
        DbgValue::Raw(raw) => {
            let inner = if (raw.starts_with('[') && raw.ends_with(']'))
                || (raw.starts_with('(') && raw.ends_with(')'))
            {
                &raw[1..raw.len() - 1]
            } else {
                return Err(format!("`{}` is not indexable", value.display()));
            };
            let parts = dbg_split_top(inner);
            match parts.get(index) {
                Some(part) if !part.starts_with("...") => Ok(dbg_parse_rendered(part)),
                _ => Err(format!(
                    "index {index} out of range for {}",
                    value.display()
                )),
            }
        }
        other => Err(format!("`{}` is not indexable", other.display())),
    }
}

/// Evaluate a `print` expression against a frame's variables
/// (locals shadow args, as in the snapshot merge).
pub fn eval_debug_expr(
    expr: &str,
    args: &[(String, String)],
    locals: &[(String, String)],
) -> Result<String, String> {
    let mut vars: Vec<(String, String)> = args.to_vec();
    for (name, value) in locals {
        if let Some(slot) = vars.iter_mut().find(|(n, _)| n == name) {
            slot.1 = value.clone();
        } else {
            vars.push((name.clone(), value.clone()));
        }
    }
    let mut parser = DbgExprParser {
        text: expr,
        pos: 0,
        vars: &vars,
    };
    let value = parser.parse_expr()?;
    parser.skip_ws();
    if parser.pos != expr.len() {
        return Err(format!(
            "unexpected `{}` after expression",
            &expr[parser.pos..]
        ));
    }
    Ok(value.display())
}

pub fn run_session(bin: &std::path::Path, prog_args: &[String], info: SessionInfo) -> ExitCode {
    let mut child = match std::process::Command::new(bin)
        .args(prog_args)
        .stdin(std::process::Stdio::piped())
        .stdout(std::process::Stdio::piped())
        .stderr(std::process::Stdio::inherit())
        .spawn()
    {
        Ok(c) => c,
        Err(e) => {
            eprintln!("yevc: cannot run instrumented program: {e}");
            return ExitCode::from(2);
        }
    };
    let mut child_in = child.stdin.take().expect("piped stdin");
    let child_out = child.stdout.take().expect("piped stdout");
    let stdin = std::io::stdin();

    let mut breakpoints: Vec<Breakpoint> = Vec::new();
    let mut next_bp_id = 1usize;
    let mut add_breakpoint = |bps: &mut Vec<Breakpoint>,
                              spec: &str,
                              cur_file: usize,
                              condition: Option<(String, String, String)>|
     -> Option<usize> {
        let (fn_name, line) = if let Ok(n) = spec.parse::<usize>() {
            (None, Some((cur_file, n)))
        } else {
            (Some(spec.to_string()), None)
        };
        let id = next_bp_id;
        next_bp_id += 1;
        bps.push(Breakpoint {
            id,
            fn_name,
            line,
            condition,
            enabled: true,
            ignore: 0,
            hits: 0,
        });
        Some(id)
    };
    for spec in &info.initial_breaks {
        add_breakpoint(&mut breakpoints, spec, 0, None);
    }
    for bp in &breakpoints {
        if let Some(f) = &bp.fn_name {
            if !info.traced.contains(f) {
                eprintln!(
                    "yevc: warning: breakpoint `{f}` is not a traced function (traced: {})",
                    info.traced.join(", ")
                );
            }
        }
        if let Some((file, line)) = bp.line {
            if !info
                .lines
                .iter()
                .any(|(fi, _, l)| *fi == file && *l == line)
            {
                eprintln!("yevc: warning: no statement at line {line} (it may never be hit)");
            }
        }
    }
    if !info.skipped.is_empty() {
        eprintln!(
            "yevc: not traced (reference-returning/variadic free functions): {}",
            info.skipped.join(", ")
        );
    }

    let mut mode = if breakpoints.is_empty() {
        RunMode::Initial
    } else {
        RunMode::Continue
    };
    let mut stack: Vec<Frame> = Vec::new();
    let mut next_frame_id = 1usize;
    // First event's thread is the main thread; program
    // output indents by its depth, not by frames parked
    // on other threads (closure27-e per-thread stacks).
    let mut main_thread: Option<i64> = None;
    // watchpoints: var name -> last seen (frame id, value)
    let mut watches: Vec<(String, Option<(usize, String)>)> = Vec::new();
    let mut quit = false;
    let mut eof = false;
    // When step/next is issued at a function-entry pause, the
    // first line event is that same function's first statement,
    // often on the definition line itself; pausing there again
    // would make `step` appear to do nothing instead of
    // entering the call on that line. Skip that one event.
    let mut skip_first_line: Option<(String, usize)> = None;

    println!(
        "yev-debug: {} (breakpoints: {}) — commands: continue, step, next, finish, break <fn|line> [if var op value], print <var>, locals, stack, list, watch <var>, set <var> <value>, help, quit",
        info.label,
        if info.initial_breaks.is_empty() {
            "none, pausing at first call".to_string()
        } else {
            info.initial_breaks.join(", ")
        }
    );
    println!("note: the program's stdin belongs to the debugger; input() in the program is not available");

    let file_label = |idx: usize| -> String {
        info.files
            .get(idx)
            .cloned()
            .unwrap_or_else(|| info.label.clone())
    };

    for raw in std::io::BufReader::new(child_out).lines() {
        let Ok(raw) = raw else { break };
        let Some(ev) = parse_event(&raw) else {
            let depth = main_thread
                .map(|tid| thread_depth(&stack, tid))
                .unwrap_or(stack.len());
            println!("{}{raw}", "  ".repeat(depth));
            continue;
        };
        if main_thread.is_none() {
            main_thread = Some(ev.thread_id);
        }
        // Apply the event to the frame stack (closure16:
        // shared reconciliation, so method frames without
        // an exit event pop when the caller resumes).
        if ev.kind == EventKind::Enter {
            println!(
                "{}> {}({}) ({}:{}, thread {})",
                "  ".repeat(thread_depth(&stack, ev.thread_id)),
                ev.fn_name,
                fmt_vars(&ev.vars),
                file_label(ev.file_idx),
                ev.line,
                ev.thread_id
            );
        }
        let (depth, entered_inferred) = apply_event(&mut stack, &mut next_frame_id, &ev);
        if ev.kind == EventKind::Exit {
            let ret =
                thread_top_idx(&stack, ev.thread_id).and_then(|i| stack[i].return_value.clone());
            println!(
                "{}< {}{}",
                "  ".repeat(depth.saturating_sub(1)),
                ev.fn_name,
                match &ret {
                    Some(v) => format!(" = {v}"),
                    None => String::new(),
                }
            );
        }

        // Decide whether to pause.
        let mut reason: Option<String> = None;
        if !eof && !quit {
            // Breakpoints.
            let frame_vars: Vec<(String, String)> =
                match thread_top_idx(&stack, ev.thread_id).map(|i| &stack[i]) {
                    Some(f) => {
                        let mut v = f.args.clone();
                        for (n, val) in &f.locals {
                            if let Some(slot) = v.iter_mut().find(|(an, _)| an == n) {
                                slot.1 = val.clone();
                            } else {
                                v.push((n.clone(), val.clone()));
                            }
                        }
                        v
                    }
                    None => Vec::new(),
                };
            for bp in breakpoints.iter_mut() {
                if !bp.enabled {
                    continue;
                }
                let hit = match ev.kind {
                    EventKind::Enter => bp.fn_name.as_deref() == Some(ev.fn_name.as_str()),
                    EventKind::Line => {
                        bp.line == Some((ev.file_idx, ev.line))
                            || (entered_inferred
                                && bp.fn_name.as_deref() == Some(ev.fn_name.as_str()))
                    }
                    EventKind::Exit => false,
                };
                if !hit {
                    continue;
                }
                if let Some(cond) = &bp.condition {
                    if !eval_condition(cond, &frame_vars) {
                        continue;
                    }
                }
                bp.hits += 1;
                if bp.ignore > 0 {
                    bp.ignore -= 1;
                    continue;
                }
                reason = Some(format!("breakpoint {}", bp.id));
                break;
            }
            // Watchpoints (checked at statement boundaries).
            if reason.is_none() && ev.kind == EventKind::Line {
                if let Some(frame) = thread_top_idx(&stack, ev.thread_id).map(|i| &stack[i]) {
                    for (name, last) in watches.iter_mut() {
                        let cur = frame
                            .locals
                            .iter()
                            .chain(frame.args.iter())
                            .find(|(n, _)| n == name)
                            .map(|(_, v)| v.clone());
                        if let Some(cur) = cur {
                            match last {
                                Some((fid, prev)) if *fid == frame.id && *prev != cur => {
                                    reason = Some(format!("watchpoint {name}: {prev} -> {cur}"));
                                    *last = Some((frame.id, cur));
                                    break;
                                }
                                _ => *last = Some((frame.id, cur)),
                            }
                        }
                    }
                }
            }
            let skip_this = ev.kind == EventKind::Line
                && skip_first_line
                    .as_ref()
                    .is_some_and(|(f, l)| f == &ev.fn_name && *l == ev.line);
            if reason.is_none() && !skip_this {
                reason = match (mode, &ev.kind) {
                    (RunMode::Initial, EventKind::Enter) => Some("initial pause".to_string()),
                    (RunMode::Step, _) => Some("step".to_string()),
                    (RunMode::Next(tid, d), EventKind::Line)
                        if ev.thread_id == tid && depth <= d =>
                    {
                        Some("next".to_string())
                    }
                    (RunMode::Next(tid, d), EventKind::Exit)
                        if ev.thread_id == tid && depth == d =>
                    {
                        Some("next (returning)".to_string())
                    }
                    (RunMode::Finish(tid, d), EventKind::Exit)
                        if ev.thread_id == tid && depth == d =>
                    {
                        Some("finish".to_string())
                    }
                    _ => None,
                };
            }
        }

        if skip_first_line.is_some() && reason.is_none() {
            // The armed skip applied to this event (or the event
            // was something else); either way it is spent. When
            // we do pause, the REPL may re-arm it.
            skip_first_line = None;
        }
        let mut pending_sets: Vec<(String, String)> = Vec::new();
        if let Some(reason) = reason {
            let cur_thread = ev.thread_id;
            let (cur_fn, cur_line, cur_file) =
                match thread_top_idx(&stack, cur_thread).map(|i| &stack[i]) {
                    Some(f) => (f.name.clone(), f.cur_line, f.file_idx),
                    None => (ev.fn_name.clone(), ev.line, ev.file_idx),
                };
            let ret_note = match (
                &ev.kind,
                thread_top_idx(&stack, cur_thread).and_then(|i| stack[i].return_value.clone()),
            ) {
                (EventKind::Exit, Some(v)) => format!(", return value = {v}"),
                _ => String::new(),
            };
            println!(
                "paused at {cur_fn} ({}:{cur_line}) thread {cur_thread} depth {depth} — {reason}{ret_note}",
                file_label(cur_file)
            );
            if cur_file == 0 {
                if let Some(src) = info.source.get(cur_line.saturating_sub(1)) {
                    println!("  {cur_line}: {}", src.trim());
                }
            }
            let mut selected = thread_frame_indices(&stack, cur_thread)
                .len()
                .saturating_sub(1);
            'repl: loop {
                print!("(yev-debug) paused at {cur_fn} depth {depth}> ");
                let _ = std::io::stdout().flush();
                let mut command = String::new();
                match stdin.read_line(&mut command) {
                    Ok(0) | Err(_) => {
                        eof = true;
                        mode = RunMode::Continue;
                        breakpoints.clear();
                        watches.clear();
                        break 'repl;
                    }
                    Ok(_) => {}
                }
                let parts: Vec<&str> = command.split_whitespace().collect();
                let thread_indices = thread_frame_indices(&stack, cur_thread);
                let frame = thread_indices.get(selected).map(|&i| &stack[i]);
                match parts.first().copied() {
                    Some("c" | "continue") => {
                        mode = RunMode::Continue;
                        break 'repl;
                    }
                    Some("s" | "step") => {
                        mode = RunMode::Step;
                        if ev.kind == EventKind::Enter {
                            skip_first_line = Some((cur_fn.clone(), cur_line));
                        }
                        break 'repl;
                    }
                    Some("n" | "next") => {
                        mode = RunMode::Next(cur_thread, depth);
                        if ev.kind == EventKind::Enter {
                            skip_first_line = Some((cur_fn.clone(), cur_line));
                        }
                        break 'repl;
                    }
                    Some("fin" | "finish") => {
                        mode = RunMode::Finish(cur_thread, depth);
                        break 'repl;
                    }
                    Some("b" | "break") => match parts.get(1) {
                        Some(spec) => {
                            let condition = if parts.get(2) == Some(&"if") {
                                match (parts.get(3), parts.get(4), parts.get(5)) {
                                    (Some(v), Some(op), Some(val))
                                        if matches!(*op, "==" | "!=" | "<" | "<=" | ">" | ">=") =>
                                    {
                                        Some((v.to_string(), op.to_string(), val.to_string()))
                                    }
                                    _ => {
                                        println!("usage: break <fn|line> if <var> <op> <value>");
                                        None
                                    }
                                }
                            } else {
                                None
                            };
                            if parts.get(2) != Some(&"if") || condition.is_some() {
                                let id =
                                    add_breakpoint(&mut breakpoints, spec, cur_file, condition)
                                        .unwrap_or(0);
                                if spec.parse::<usize>().is_ok() {
                                    println!("breakpoint {id} set at line {spec}");
                                } else {
                                    println!("breakpoint set at {spec}");
                                }
                            }
                        }
                        None => println!("usage: break <fn|line> [if <var> <op> <value>]"),
                    },
                    Some("delete" | "d") => {
                        match parts.get(1).and_then(|s| s.parse::<usize>().ok()) {
                            Some(id) => {
                                let before = breakpoints.len();
                                breakpoints.retain(|b| b.id != id);
                                if breakpoints.len() < before {
                                    println!("breakpoint {id} deleted");
                                } else {
                                    println!("no breakpoint {id}");
                                }
                            }
                            None => println!("usage: delete <id>"),
                        }
                    }
                    Some(cmd @ ("disable" | "enable")) => {
                        match parts.get(1).and_then(|s| s.parse::<usize>().ok()) {
                            Some(id) => match breakpoints.iter_mut().find(|b| b.id == id) {
                                Some(bp) => {
                                    bp.enabled = cmd == "enable";
                                    println!("breakpoint {id} {cmd}d");
                                }
                                None => println!("no breakpoint {id}"),
                            },
                            None => println!("usage: {cmd} <id>"),
                        }
                    }
                    Some("ignore") => {
                        match (
                            parts.get(1).and_then(|s| s.parse::<usize>().ok()),
                            parts.get(2).and_then(|s| s.parse::<usize>().ok()),
                        ) {
                            (Some(id), Some(n)) => {
                                match breakpoints.iter_mut().find(|b| b.id == id) {
                                    Some(bp) => {
                                        bp.ignore = n;
                                        println!("breakpoint {id} will ignore the next {n} hits");
                                    }
                                    None => println!("no breakpoint {id}"),
                                }
                            }
                            _ => println!("usage: ignore <id> <count>"),
                        }
                    }
                    Some("watch") => match parts.get(1) {
                        Some(name) => {
                            watches.push((name.to_string(), None));
                            println!("watchpoint set on {name} (checked at statement boundaries)");
                        }
                        None => println!("usage: watch <var>"),
                    },
                    Some("set") => match (parts.get(1), parts.get(2)) {
                        (Some(name), Some(_)) => {
                            let value = parts[2..].join(" ");
                            if ev.kind == EventKind::Exit {
                                println!("set is only available at a line or entry pause (locals are live there)");
                            } else {
                                let key = (cur_file, cur_fn.clone(), cur_line);
                                let known = info
                                    .settable
                                    .get(&key)
                                    .and_then(|vars| vars.iter().find(|(n, _)| n == name))
                                    .map(|(_, kind)| kind.clone());
                                match known {
                                    Some(kind) => {
                                        let valid = match kind.as_str() {
                                            "int" => value.parse::<i64>().is_ok(),
                                            "bool" => matches!(value.as_str(), "true" | "false"),
                                            "float" => value
                                                .parse::<f64>()
                                                .map(|v| v.is_finite())
                                                .unwrap_or(false),
                                            _ => true,
                                        };
                                        if valid {
                                            println!("{name} = {value} (applies on resume)");
                                            pending_sets
                                                .push((name.to_string(), value));
                                        } else {
                                            println!("invalid {kind} value `{value}`");
                                        }
                                    }
                                    None => println!(
                                        "`{name}` is not a mutable Int/Float/Bool/String local, parameter or field at this line"
                                    ),
                                }
                            }
                        }
                        _ => println!("usage: set <var> <value>"),
                    },
                    Some("p" | "print") => match (parts.get(1), frame) {
                        (Some(_), Some(f)) => {
                            let expr = command
                                .trim()
                                .split_once(char::is_whitespace)
                                .map(|(_, rest)| rest.trim())
                                .unwrap_or("");
                            // A bare name keeps the historical
                            // `name = value` shape.
                            let bare = f
                                .locals
                                .iter()
                                .chain(f.args.iter())
                                .find(|(n, _)| n == expr);
                            match bare {
                                Some((n, v)) => println!("{n} = {v}"),
                                None => match eval_debug_expr(expr, &f.args, &f.locals) {
                                    Ok(value) => println!("{expr} = {value}"),
                                    Err(e) => println!("print: {e}"),
                                },
                            }
                        }
                        _ => println!("usage: print <expr>"),
                    },
                    Some("locals" | "info")
                        if parts.first() == Some(&"locals") || parts.get(1) == Some(&"locals") =>
                    {
                        if let Some(f) = frame {
                            println!("locals of {}: {}", f.name, fmt_vars(&f.locals));
                        }
                    }
                    Some("args") => {
                        if let Some(f) = frame {
                            println!("args of {}: {}", f.name, fmt_vars(&f.args));
                        }
                    }
                    Some("stack" | "bt" | "backtrace") => {
                        let mut seen_threads: Vec<i64> = Vec::new();
                        for f in &stack {
                            if !seen_threads.contains(&f.thread_id) {
                                seen_threads.push(f.thread_id);
                            }
                        }
                        for tid in seen_threads {
                            println!(
                                "  thread {tid}{}:",
                                if tid == cur_thread { " (paused)" } else { "" }
                            );
                            for (i, &idx) in thread_frame_indices(&stack, tid).iter().enumerate() {
                                let f = &stack[idx];
                                println!(
                                    "    #{i} {}({}) at {}:{}{}",
                                    f.name,
                                    fmt_vars(&f.args),
                                    file_label(f.file_idx),
                                    f.cur_line,
                                    if tid == cur_thread && i == selected {
                                        "  <- selected"
                                    } else {
                                        ""
                                    }
                                );
                            }
                        }
                    }
                    Some("threads") => {
                        let mut seen_threads: Vec<i64> = Vec::new();
                        for f in &stack {
                            if !seen_threads.contains(&f.thread_id) {
                                seen_threads.push(f.thread_id);
                            }
                        }
                        if seen_threads.is_empty() {
                            println!("  thread {cur_thread} (paused, no frames)");
                        }
                        for tid in seen_threads {
                            let top = thread_top_idx(&stack, tid).map(|i| &stack[i]);
                            println!(
                                "  thread {tid}{} depth {} top {}",
                                if tid == cur_thread { " (paused)" } else { "" },
                                thread_depth(&stack, tid),
                                top.map(|f| f.name.as_str()).unwrap_or("-")
                            );
                        }
                    }
                    Some("up") => {
                        if selected + 1 < thread_indices.len() {
                            selected += 1;
                        }
                        if let Some(f) = thread_indices.get(selected).map(|&i| &stack[i]) {
                            println!(
                                "frame #{selected} {} at {}:{}",
                                f.name,
                                file_label(f.file_idx),
                                f.cur_line
                            );
                        }
                    }
                    Some("down") => {
                        selected = selected.saturating_sub(1);
                        if let Some(f) = thread_indices.get(selected).map(|&i| &stack[i]) {
                            println!(
                                "frame #{selected} {} at {}:{}",
                                f.name,
                                file_label(f.file_idx),
                                f.cur_line
                            );
                        }
                    }
                    Some("frame") => match parts.get(1).and_then(|s| s.parse::<usize>().ok()) {
                        Some(i) if i < thread_indices.len() => {
                            selected = i;
                            let f = &stack[thread_indices[i]];
                            println!(
                                "frame #{i} {} at {}:{}",
                                f.name,
                                file_label(f.file_idx),
                                f.cur_line
                            );
                        }
                        _ => println!("usage: frame <index> (see stack)"),
                    },
                    Some("list" | "l") => {
                        let center = parts
                            .get(1)
                            .and_then(|s| s.parse::<usize>().ok())
                            .unwrap_or(cur_line);
                        if cur_file != 0 && parts.get(1).is_none() {
                            println!(
                                "(source listing is for the root file; paused in {})",
                                file_label(cur_file)
                            );
                        } else {
                            let start = center.saturating_sub(5).max(1);
                            for ln in start..=(center + 5) {
                                if let Some(src) = info.source.get(ln - 1) {
                                    println!(
                                        "{}{ln}: {src}",
                                        if ln == cur_line { "=> " } else { "   " }
                                    );
                                }
                            }
                        }
                    }
                    Some("info") => match parts.get(1).copied() {
                        Some("breakpoints") => {
                            if breakpoints.is_empty() {
                                println!("no breakpoints");
                            }
                            for bp in &breakpoints {
                                println!("{}", bp.describe(&info.files));
                            }
                        }
                        Some("functions") => {
                            println!("traced functions: {}", info.traced.join(", "));
                        }
                        _ => println!("usage: info breakpoints|functions|locals"),
                    },
                    Some("breakpoints") => {
                        if breakpoints.is_empty() {
                            println!("no breakpoints");
                        }
                        for bp in &breakpoints {
                            println!("{}", bp.describe(&info.files));
                        }
                        println!("traced functions: {}", info.traced.join(", "));
                    }
                    Some("q" | "quit") => {
                        quit = true;
                        mode = RunMode::Continue;
                        breakpoints.clear();
                        let _ = child.kill();
                        break 'repl;
                    }
                    Some("help" | "h" | "?") => {
                        println!("continue (c), step (s) to next statement/call, next (n) over calls, finish (fin) to return");
                        println!("break (b) <fn|line> [if <var> <op> <value>], delete/disable/enable/ignore <id> [count], info breakpoints");
                        println!("print (p) <var>, locals, args, stack (bt), threads, up/down/frame <i>, list [line], watch <var>, set <var> <value>, quit (q)");
                    }
                    Some(other) => {
                        println!("unknown command `{other}` (help for list)")
                    }
                    None => {}
                }
            }
        }
        if quit {
            break;
        }
        // Release the child: pending `set` commands, then `go`.
        // In trace mode there is no waiting child; run_session is
        // debug-only, so every event here blocks on this reply.
        for (name, value) in &pending_sets {
            let _ = writeln!(child_in, "set\t{name}\t{value}");
        }
        if child_in.write_all(b"go\n").is_err() {
            break;
        }
        let _ = child_in.flush();
        if ev.kind == EventKind::Exit {
            pop_exit_frame(&mut stack, ev.thread_id, &ev.fn_name);
        }
    }
    drop(child_in);
    let status = child.wait();
    if quit {
        println!("yev-debug: quit");
        return ExitCode::SUCCESS;
    }
    match status {
        Ok(s) if s.success() => {
            println!("yev-debug: program exited ok");
            ExitCode::SUCCESS
        }
        Ok(s) => {
            println!("yev-debug: program exited with {s}");
            ExitCode::from(1)
        }
        Err(e) => {
            eprintln!("yevc: cannot wait for program: {e}");
            ExitCode::from(2)
        }
    }
}

// ---- closure stage 8: Debug Adapter Protocol host ----
// `yevc dap <file.yev>` speaks DAP (the editor protocol VS Code
// and friends use) over stdin/stdout, driving the same
// instrumented child as `yevc debug`: initialize, launch,
// setBreakpoints (line + condition + hitCondition count),
// configurationDone, stopped/continued/exited/terminated events,
// threads, stackTrace, scopes, variables, setVariable
// (closure12), continue/next/stepIn/stepOut, evaluate (the
// print-expression evaluator), disconnect.
// The program is fixed by the command line (the instrumented
// binary is built before the session, like `yevc debug`); a
// launch request naming a different program is refused rather
// than silently debugging something else.

#[derive(Clone, Debug)]
enum DapJson {
    Null,
    Bool(bool),
    Num(f64),
    Str(String),
    Arr(Vec<DapJson>),
    Obj(Vec<(String, DapJson)>),
}

impl DapJson {
    fn get(&self, key: &str) -> Option<&DapJson> {
        match self {
            DapJson::Obj(fields) => fields.iter().find(|(k, _)| k == key).map(|(_, v)| v),
            _ => None,
        }
    }
    fn as_str(&self) -> Option<&str> {
        match self {
            DapJson::Str(s) => Some(s),
            _ => None,
        }
    }
    fn as_i64(&self) -> Option<i64> {
        match self {
            DapJson::Num(n) => Some(*n as i64),
            _ => None,
        }
    }
    fn as_bool(&self) -> Option<bool> {
        match self {
            DapJson::Bool(b) => Some(*b),
            _ => None,
        }
    }
}

struct DapParser<'a> {
    chars: Vec<char>,
    pos: usize,
    depth: usize,
    _marker: std::marker::PhantomData<&'a ()>,
}

impl DapParser<'_> {
    fn parse(text: &str) -> Option<DapJson> {
        let mut parser = DapParser {
            chars: text.chars().collect(),
            pos: 0,
            depth: 0,
            _marker: std::marker::PhantomData,
        };
        let value = parser.value()?;
        parser.ws();
        if parser.pos == parser.chars.len() {
            Some(value)
        } else {
            None
        }
    }
    fn ws(&mut self) {
        while self.pos < self.chars.len() && self.chars[self.pos].is_whitespace() {
            self.pos += 1;
        }
    }
    fn value(&mut self) -> Option<DapJson> {
        if self.depth >= 64 {
            return None;
        }
        self.depth += 1;
        let result = self.value_inner();
        self.depth -= 1;
        result
    }
    fn value_inner(&mut self) -> Option<DapJson> {
        self.ws();
        match *self.chars.get(self.pos)? {
            '{' => {
                self.pos += 1;
                let mut fields = Vec::new();
                loop {
                    self.ws();
                    if self.chars.get(self.pos) == Some(&'}') {
                        self.pos += 1;
                        return Some(DapJson::Obj(fields));
                    }
                    let key = match self.value()? {
                        DapJson::Str(s) => s,
                        _ => return None,
                    };
                    self.ws();
                    if self.chars.get(self.pos) != Some(&':') {
                        return None;
                    }
                    self.pos += 1;
                    let value = self.value()?;
                    fields.push((key, value));
                    self.ws();
                    match self.chars.get(self.pos) {
                        Some(',') => self.pos += 1,
                        Some('}') => {}
                        _ => return None,
                    }
                }
            }
            '[' => {
                self.pos += 1;
                let mut items = Vec::new();
                loop {
                    self.ws();
                    if self.chars.get(self.pos) == Some(&']') {
                        self.pos += 1;
                        return Some(DapJson::Arr(items));
                    }
                    items.push(self.value()?);
                    self.ws();
                    match self.chars.get(self.pos) {
                        Some(',') => self.pos += 1,
                        Some(']') => {}
                        _ => return None,
                    }
                }
            }
            '"' => {
                self.pos += 1;
                let mut out = String::new();
                loop {
                    let c = *self.chars.get(self.pos)?;
                    self.pos += 1;
                    match c {
                        '"' => return Some(DapJson::Str(out)),
                        '\\' => {
                            let e = *self.chars.get(self.pos)?;
                            self.pos += 1;
                            match e {
                                'n' => out.push('\n'),
                                't' => out.push('\t'),
                                'r' => out.push('\r'),
                                'b' => out.push('\u{8}'),
                                'f' => out.push('\u{c}'),
                                'u' => {
                                    let hex: String =
                                        self.chars[self.pos..self.pos + 4].iter().collect();
                                    self.pos += 4;
                                    let code = u32::from_str_radix(&hex, 16).ok()?;
                                    // Surrogate pairs: combine when present.
                                    if (0xD800..0xDC00).contains(&code)
                                        && self.chars.get(self.pos) == Some(&'\\')
                                        && self.chars.get(self.pos + 1) == Some(&'u')
                                    {
                                        let hex2: String =
                                            self.chars[self.pos + 2..self.pos + 6].iter().collect();
                                        if let Ok(low) = u32::from_str_radix(&hex2, 16) {
                                            self.pos += 6;
                                            let combined =
                                                0x10000 + ((code - 0xD800) << 10) + (low - 0xDC00);
                                            out.push(char::from_u32(combined)?);
                                            continue;
                                        }
                                    }
                                    out.push(char::from_u32(code).unwrap_or('\u{fffd}'));
                                }
                                other => out.push(other),
                            }
                        }
                        other => out.push(other),
                    }
                }
            }
            't' => self.literal("true", DapJson::Bool(true)),
            'f' => self.literal("false", DapJson::Bool(false)),
            'n' => self.literal("null", DapJson::Null),
            _ => {
                let start = self.pos;
                while self.pos < self.chars.len()
                    && matches!(
                        self.chars[self.pos],
                        '0'..='9' | '-' | '+' | '.' | 'e' | 'E'
                    )
                {
                    self.pos += 1;
                }
                let text: String = self.chars[start..self.pos].iter().collect();
                text.parse::<f64>().ok().map(DapJson::Num)
            }
        }
    }
    fn literal(&mut self, word: &str, value: DapJson) -> Option<DapJson> {
        let text: String = self.chars[self.pos..].iter().take(word.len()).collect();
        if text == word {
            self.pos += word.len();
            Some(value)
        } else {
            None
        }
    }
}

fn dap_escape(s: &str) -> String {
    crate::tools::json_escape(s)
}

struct DapWriter {
    seq: i64,
    out: Box<dyn Write>,
}

impl DapWriter {
    fn send(&mut self, body: String) {
        let _ = write!(self.out, "Content-Length: {}\r\n\r\n{}", body.len(), body);
        let _ = self.out.flush();
    }
    fn response(&mut self, request_seq: i64, command: &str, success: bool, body: &str) {
        self.seq += 1;
        let seq = self.seq;
        self.send(format!(
            "{{\"seq\":{seq},\"type\":\"response\",\"request_seq\":{request_seq},\"success\":{success},\"command\":\"{}\",\"body\":{body}}}",
            dap_escape(command)
        ));
    }
    fn event(&mut self, name: &str, body: &str) {
        self.seq += 1;
        let seq = self.seq;
        self.send(format!(
            "{{\"seq\":{seq},\"type\":\"event\",\"event\":\"{}\",\"body\":{body}}}",
            dap_escape(name)
        ));
    }
}

/// Read one DAP message (Content-Length framed) from stdin.
fn dap_read_message(reader: &mut impl BufRead) -> Option<String> {
    let mut length: Option<usize> = None;
    loop {
        let mut line = String::new();
        match reader.read_line(&mut line) {
            Ok(0) | Err(_) => return None,
            Ok(_) => {}
        }
        if line.len() > 8192 {
            return None;
        }
        let line = line.trim_end();
        if line.is_empty() {
            break;
        }
        if let Some(value) = line.strip_prefix("Content-Length:") {
            length = value.trim().parse().ok();
        }
    }
    let length = length?;
    if length > 16 * 1024 * 1024 {
        return None;
    }
    let mut buf = vec![0u8; length];
    reader.read_exact(&mut buf).ok()?;
    String::from_utf8(buf).ok()
}

/// Remote debugging decision (closure15): DAP over TCP is
/// loopback-only. A debug adapter can set variables and run
/// the program, so binding a routable address would be a
/// remote-code-execution endpoint; editors on another machine
/// reach it through an SSH tunnel to the loopback port, the
/// same posture as Studio. Device debugging stays with the
/// final phone stage.
pub fn validate_dap_listen(addr: &str) -> Result<std::net::SocketAddr, String> {
    let parsed: std::net::SocketAddr = addr.parse().map_err(|_| {
        format!("`dap --listen` needs an IP:port address like 127.0.0.1:4711, found `{addr}`")
    })?;
    if !parsed.ip().is_loopback() {
        return Err(format!(
            "`dap --listen {addr}` refused: remote debugging binds loopback only \
             (use an SSH tunnel to reach it from another machine)"
        ));
    }
    Ok(parsed)
}

pub fn run_dap_session(
    bin: &std::path::Path,
    prog_args: &[String],
    listen: Option<&str>,
    info: SessionInfo,
) -> ExitCode {
    use std::sync::mpsc;
    // Transport: stdin/stdout by default, or one TCP client on
    // a loopback address with --listen (closure15).
    let (reader_box, writer_box): (Box<dyn std::io::Read + Send>, Box<dyn Write>) = match listen {
        None => (Box::new(std::io::stdin()), Box::new(std::io::stdout())),
        Some(addr) => {
            let parsed = match validate_dap_listen(addr) {
                Ok(v) => v,
                Err(e) => {
                    eprintln!("yevc: {e}");
                    return ExitCode::from(2);
                }
            };
            let listener = match std::net::TcpListener::bind(parsed) {
                Ok(v) => v,
                Err(e) => {
                    eprintln!("yevc: cannot listen on {addr}: {e}");
                    return ExitCode::from(2);
                }
            };
            let bound = listener.local_addr().unwrap_or(parsed);
            eprintln!("yevc dap: listening on {bound} (loopback only, one client)");
            match listener.accept() {
                Ok((stream, peer)) => {
                    eprintln!("yevc dap: client connected from {peer}");
                    let read_half = match stream.try_clone() {
                        Ok(v) => v,
                        Err(e) => {
                            eprintln!("yevc: cannot clone dap socket: {e}");
                            return ExitCode::from(2);
                        }
                    };
                    (Box::new(read_half), Box::new(stream))
                }
                Err(e) => {
                    eprintln!("yevc: dap accept failed: {e}");
                    return ExitCode::from(2);
                }
            }
        }
    };
    let (req_tx, req_rx) = mpsc::channel::<DapJson>();
    std::thread::spawn(move || {
        let mut reader = std::io::BufReader::new(reader_box);
        while let Some(message) = dap_read_message(&mut reader) {
            match DapParser::parse(&message) {
                Some(json) => {
                    if req_tx.send(json).is_err() {
                        break;
                    }
                }
                None => break,
            }
        }
    });

    let mut writer = DapWriter {
        seq: 0,
        out: writer_box,
    };
    let mut breakpoints: Vec<Breakpoint> = Vec::new();
    let mut next_bp_id = 1usize;
    let mut stop_on_entry = false;
    let mut launched = false;
    let mut configured = false;
    let mut child: Option<std::process::Child> = None;
    let mut child_in: Option<std::process::ChildStdin> = None;
    let (ev_tx, ev_rx) = mpsc::channel::<String>();
    let mut stack: Vec<Frame> = Vec::new();
    let mut next_frame_id = 1usize;
    let mut mode = RunMode::Continue;
    let mut paused = false;
    let mut child_done = false;
    let mut exit_code = 0i64;
    let mut skip_first_line: Option<(String, usize)> = None;
    let mut pending_release = false;
    let mut paused_on_exit = false;
    // Closure12 DAP setVariable: where the child is paused
    // (file, function, line, is-exit) and the sets queued for
    // release, validated against the same settable registry
    // the REPL `set` command uses.
    let mut paused_at: Option<(usize, String, usize, bool)> = None;
    // Closure27-e per-thread identity.
    let mut seen_threads: Vec<i64> = Vec::new();
    let mut paused_thread: i64 = 1;
    let mut pending_sets: Vec<(String, String)> = Vec::new();

    let file_label = |idx: usize| -> String {
        info.files
            .get(idx)
            .cloned()
            .unwrap_or_else(|| info.label.clone())
    };

    loop {
        // Child events first (non-blocking drain), then requests.
        let mut progressed = false;
        while let Ok(raw) = ev_rx.try_recv() {
            progressed = true;
            let Some(ev) = parse_event(&raw) else {
                writer.event(
                    "output",
                    &format!(
                        "{{\"category\":\"stdout\",\"output\":\"{}\\n\"}}",
                        dap_escape(&raw)
                    ),
                );
                continue;
            };
            if !seen_threads.contains(&ev.thread_id) {
                seen_threads.push(ev.thread_id);
            }
            let (depth, entered_inferred) = apply_event(&mut stack, &mut next_frame_id, &ev);
            // Pause decision, same rules as the REPL host.
            let mut reason: Option<&str> = None;
            let frame_vars: Vec<(String, String)> =
                match thread_top_idx(&stack, ev.thread_id).map(|i| &stack[i]) {
                    Some(f) => {
                        let mut v = f.args.clone();
                        for (n, val) in &f.locals {
                            if let Some(slot) = v.iter_mut().find(|(an, _)| an == n) {
                                slot.1 = val.clone();
                            } else {
                                v.push((n.clone(), val.clone()));
                            }
                        }
                        v
                    }
                    None => Vec::new(),
                };
            for bp in breakpoints.iter_mut() {
                if !bp.enabled {
                    continue;
                }
                let hit = match ev.kind {
                    EventKind::Enter => bp.fn_name.as_deref() == Some(ev.fn_name.as_str()),
                    EventKind::Line => {
                        bp.line == Some((ev.file_idx, ev.line))
                            || (entered_inferred
                                && bp.fn_name.as_deref() == Some(ev.fn_name.as_str()))
                    }
                    EventKind::Exit => false,
                };
                if !hit {
                    continue;
                }
                if let Some(cond) = &bp.condition {
                    if !eval_condition(cond, &frame_vars) {
                        continue;
                    }
                }
                bp.hits += 1;
                if bp.ignore > 0 {
                    bp.ignore -= 1;
                    continue;
                }
                reason = Some("breakpoint");
                break;
            }
            let skip_this = ev.kind == EventKind::Line
                && skip_first_line
                    .as_ref()
                    .is_some_and(|(f, l)| f == &ev.fn_name && *l == ev.line);
            if reason.is_none() && !skip_this {
                reason = match (mode, &ev.kind) {
                    (RunMode::Initial, EventKind::Enter) => Some("entry"),
                    (RunMode::Step, _) => Some("step"),
                    (RunMode::Next(tid, d), EventKind::Line)
                        if ev.thread_id == tid && depth <= d =>
                    {
                        Some("step")
                    }
                    (RunMode::Next(tid, d), EventKind::Exit)
                        if ev.thread_id == tid && depth == d =>
                    {
                        Some("step")
                    }
                    (RunMode::Finish(tid, d), EventKind::Exit)
                        if ev.thread_id == tid && depth == d =>
                    {
                        Some("step")
                    }
                    _ => None,
                };
            }
            if skip_first_line.is_some() && reason.is_none() {
                skip_first_line = None;
            }
            if let Some(reason) = reason {
                paused = true;
                paused_thread = ev.thread_id;
                writer.event(
                    "stopped",
                    &format!(
                        "{{\"reason\":\"{reason}\",\"threadId\":{},\"allThreadsStopped\":true}}",
                        ev.thread_id
                    ),
                );
                // Do not release the child until the client
                // continues/steps; further child events cannot
                // arrive while it blocks on stdin.
                pending_release = true;
                paused_on_exit = ev.kind == EventKind::Exit;
                paused_at = Some((
                    ev.file_idx,
                    ev.fn_name.clone(),
                    ev.line,
                    ev.kind == EventKind::Exit,
                ));
            } else {
                if let Some(stdin) = child_in.as_mut() {
                    let _ = stdin.write_all(b"go\n");
                    let _ = stdin.flush();
                }
                if ev.kind == EventKind::Exit {
                    pop_exit_frame(&mut stack, ev.thread_id, &ev.fn_name);
                }
            }
            let _ = depth;
        }
        // Child termination.
        if child.is_some() && !child_done {
            if let Some(c) = child.as_mut() {
                if let Ok(Some(status)) = c.try_wait() {
                    child_done = true;
                    exit_code = status.code().unwrap_or(1) as i64;
                    writer.event("exited", &format!("{{\"exitCode\":{exit_code}}}"));
                    writer.event("terminated", "{}");
                }
            }
        }
        match req_rx.recv_timeout(std::time::Duration::from_millis(20)) {
            Ok(request) => {
                progressed = true;
                let request_seq = request.get("seq").and_then(|v| v.as_i64()).unwrap_or(0);
                let command = request
                    .get("command")
                    .and_then(|v| v.as_str())
                    .unwrap_or("")
                    .to_string();
                let args = request.get("arguments").cloned().unwrap_or(DapJson::Null);
                match command.as_str() {
                    "initialize" => {
                        writer.response(
                            request_seq,
                            &command,
                            true,
                            "{\"supportsConfigurationDoneRequest\":true,\"supportsConditionalBreakpoints\":true,\"supportsHitConditionalBreakpoints\":true,\"supportsEvaluateForHovers\":true,\"supportsSetVariable\":true,\"supportsStepBack\":false,\"supportTerminateDebuggee\":true}",
                        );
                    }
                    "launch" => {
                        if let Some(program) = args.get("program").and_then(|v| v.as_str()) {
                            let wanted = std::path::Path::new(program)
                                .file_name()
                                .map(|n| n.to_string_lossy().to_string())
                                .unwrap_or_default();
                            let ours = std::path::Path::new(&info.label)
                                .file_name()
                                .map(|n| n.to_string_lossy().to_string())
                                .unwrap_or_default();
                            if !wanted.is_empty() && wanted != ours {
                                writer.response(
                                    request_seq,
                                    &command,
                                    false,
                                    &format!(
                                        "{{\"error\":{{\"id\":1,\"format\":\"this adapter was started for {}; launch program {} does not match\"}}}}",
                                        dap_escape(&info.label),
                                        dap_escape(program)
                                    ),
                                );
                                continue;
                            }
                        }
                        stop_on_entry = args
                            .get("stopOnEntry")
                            .and_then(|v| v.as_bool())
                            .unwrap_or(false);
                        launched = true;
                        writer.response(request_seq, &command, true, "{}");
                        writer.event("initialized", "{}");
                    }
                    "setBreakpoints" => {
                        let source_path = args
                            .get("source")
                            .and_then(|s| s.get("path"))
                            .and_then(|v| v.as_str())
                            .unwrap_or("")
                            .to_string();
                        let file_idx = info
                            .files
                            .iter()
                            .position(|f| {
                                f == &source_path
                                    || std::path::Path::new(f).file_name()
                                        == std::path::Path::new(&source_path).file_name()
                            })
                            .unwrap_or(0);
                        breakpoints.retain(|bp| bp.line.map(|(f, _)| f) != Some(file_idx));
                        let mut verified: Vec<String> = Vec::new();
                        if let Some(DapJson::Arr(items)) = args.get("breakpoints") {
                            for item in items {
                                let line = item.get("line").and_then(|v| v.as_i64()).unwrap_or(0);
                                if line < 1 {
                                    verified.push(
                                        "{\"verified\":false,\"message\":\"bad line\"}".to_string(),
                                    );
                                    continue;
                                }
                                let line = line as usize;
                                let condition = item
                                    .get("condition")
                                    .and_then(|v| v.as_str())
                                    .and_then(|text| {
                                        let parts: Vec<&str> = text.split_whitespace().collect();
                                        match parts.as_slice() {
                                            [var, op, value]
                                                if matches!(
                                                    *op,
                                                    "==" | "!=" | "<" | "<=" | ">" | ">="
                                                ) =>
                                            {
                                                Some((
                                                    var.to_string(),
                                                    op.to_string(),
                                                    value.to_string(),
                                                ))
                                            }
                                            _ => None,
                                        }
                                    });
                                let ignore = item
                                    .get("hitCondition")
                                    .and_then(|v| v.as_str())
                                    .and_then(|text| {
                                        text.trim()
                                            .trim_start_matches(">=")
                                            .trim()
                                            .parse::<usize>()
                                            .ok()
                                    })
                                    .map(|n| n.saturating_sub(1))
                                    .unwrap_or(0);
                                let known = info
                                    .lines
                                    .iter()
                                    .any(|(fi, _, l)| *fi == file_idx && *l == line);
                                let id = next_bp_id;
                                next_bp_id += 1;
                                breakpoints.push(Breakpoint {
                                    id,
                                    fn_name: None,
                                    line: Some((file_idx, line)),
                                    condition,
                                    enabled: true,
                                    ignore,
                                    hits: 0,
                                });
                                verified.push(format!(
                                    "{{\"id\":{id},\"verified\":{},\"line\":{line}{}}}",
                                    known,
                                    if known {
                                        String::new()
                                    } else {
                                        ",\"message\":\"no statement at this line (may never be hit)\""
                                            .to_string()
                                    }
                                ));
                            }
                        }
                        writer.response(
                            request_seq,
                            &command,
                            true,
                            &format!("{{\"breakpoints\":[{}]}}", verified.join(",")),
                        );
                    }
                    "setFunctionBreakpoints" => {
                        breakpoints.retain(|bp| bp.fn_name.is_none());
                        let mut verified: Vec<String> = Vec::new();
                        if let Some(DapJson::Arr(items)) = args.get("breakpoints") {
                            for item in items {
                                let name = item
                                    .get("name")
                                    .and_then(|v| v.as_str())
                                    .unwrap_or("")
                                    .to_string();
                                let known = info.traced.contains(&name);
                                let id = next_bp_id;
                                next_bp_id += 1;
                                breakpoints.push(Breakpoint {
                                    id,
                                    fn_name: Some(name),
                                    line: None,
                                    condition: None,
                                    enabled: true,
                                    ignore: 0,
                                    hits: 0,
                                });
                                verified.push(format!("{{\"id\":{id},\"verified\":{known}}}"));
                            }
                        }
                        writer.response(
                            request_seq,
                            &command,
                            true,
                            &format!("{{\"breakpoints\":[{}]}}", verified.join(",")),
                        );
                    }
                    "setExceptionBreakpoints" => {
                        writer.response(request_seq, &command, true, "{}");
                    }
                    "configurationDone" => {
                        configured = true;
                        writer.response(request_seq, &command, true, "{}");
                        if launched && child.is_none() && !child_done {
                            mode = if stop_on_entry {
                                RunMode::Initial
                            } else {
                                RunMode::Continue
                            };
                            match std::process::Command::new(bin)
                                .args(prog_args)
                                .stdin(std::process::Stdio::piped())
                                .stdout(std::process::Stdio::piped())
                                .stderr(std::process::Stdio::inherit())
                                .spawn()
                            {
                                Ok(mut c) => {
                                    child_in = c.stdin.take();
                                    if let Some(stdout) = c.stdout.take() {
                                        let tx = ev_tx.clone();
                                        std::thread::spawn(move || {
                                            for line in std::io::BufReader::new(stdout).lines() {
                                                match line {
                                                    Ok(line) => {
                                                        if tx.send(line).is_err() {
                                                            break;
                                                        }
                                                    }
                                                    Err(_) => break,
                                                }
                                            }
                                        });
                                    }
                                    child = Some(c);
                                }
                                Err(e) => {
                                    writer.event(
                                        "output",
                                        &format!(
                                            "{{\"category\":\"stderr\",\"output\":\"cannot run instrumented program: {}\\n\"}}",
                                            dap_escape(&e.to_string())
                                        ),
                                    );
                                    child_done = true;
                                    writer.event("terminated", "{}");
                                }
                            }
                        }
                    }
                    "threads" => {
                        let threads: Vec<String> = if seen_threads.is_empty() {
                            vec!["{\"id\":1,\"name\":\"main\"}".to_string()]
                        } else {
                            seen_threads
                                .iter()
                                .enumerate()
                                .map(|(i, tid)| {
                                    format!(
                                        "{{\"id\":{tid},\"name\":\"{}\"}}",
                                        if i == 0 {
                                            "main".to_string()
                                        } else {
                                            format!("thread-{tid}")
                                        }
                                    )
                                })
                                .collect()
                        };
                        writer.response(
                            request_seq,
                            &command,
                            true,
                            &format!("{{\"threads\":[{}]}}", threads.join(",")),
                        );
                    }
                    "stackTrace" => {
                        let requested_thread = args
                            .get("threadId")
                            .and_then(|v| v.as_i64())
                            .unwrap_or(paused_thread);
                        // Compatibility: threadId 1 named the
                        // main thread before per-thread ids
                        // (closure27-e); map it to the first
                        // seen thread when no OS thread has
                        // id 1.
                        let want_thread = if requested_thread == 1 && !seen_threads.contains(&1) {
                            seen_threads.first().copied().unwrap_or(paused_thread)
                        } else {
                            requested_thread
                        };
                        let frames: Vec<String> = stack
                            .iter()
                            .filter(|f| f.thread_id == want_thread)
                            .rev()
                            .map(|f| {
                                format!(
                                    "{{\"id\":{},\"name\":\"{}\",\"source\":{{\"name\":\"{}\",\"path\":\"{}\"}},\"line\":{},\"column\":1}}",
                                    f.id,
                                    dap_escape(&f.name),
                                    dap_escape(&file_label(f.file_idx)),
                                    dap_escape(&file_label(f.file_idx)),
                                    f.cur_line
                                )
                            })
                            .collect();
                        writer.response(
                            request_seq,
                            &command,
                            true,
                            &format!(
                                "{{\"stackFrames\":[{}],\"totalFrames\":{}}}",
                                frames.join(","),
                                frames.len()
                            ),
                        );
                    }
                    "scopes" => {
                        let frame_id = args.get("frameId").and_then(|v| v.as_i64()).unwrap_or(0);
                        writer.response(
                            request_seq,
                            &command,
                            true,
                            &format!(
                                "{{\"scopes\":[{{\"name\":\"Locals\",\"variablesReference\":{},\"expensive\":false}}]}}",
                                frame_id.max(1)
                            ),
                        );
                    }
                    "variables" => {
                        let reference = args
                            .get("variablesReference")
                            .and_then(|v| v.as_i64())
                            .unwrap_or(0);
                        let vars: Vec<String> = stack
                            .iter()
                            .find(|f| f.id as i64 == reference)
                            .map(|f| {
                                let mut merged: Vec<(String, String)> = f.args.clone();
                                for (n, v) in &f.locals {
                                    if let Some(slot) =
                                        merged.iter_mut().find(|(an, _)| an == n)
                                    {
                                        slot.1 = v.clone();
                                    } else {
                                        merged.push((n.clone(), v.clone()));
                                    }
                                }
                                merged
                                    .iter()
                                    .map(|(n, v)| {
                                        format!(
                                            "{{\"name\":\"{}\",\"value\":\"{}\",\"variablesReference\":0}}",
                                            dap_escape(n),
                                            dap_escape(v)
                                        )
                                    })
                                    .collect()
                            })
                            .unwrap_or_default();
                        writer.response(
                            request_seq,
                            &command,
                            true,
                            &format!("{{\"variables\":[{}]}}", vars.join(",")),
                        );
                    }
                    "evaluate" => {
                        let expr = args
                            .get("expression")
                            .and_then(|v| v.as_str())
                            .unwrap_or("")
                            .to_string();
                        let frame_id = args.get("frameId").and_then(|v| v.as_i64());
                        let frame = frame_id
                            .and_then(|id| stack.iter().find(|f| f.id as i64 == id))
                            .or_else(|| thread_top_idx(&stack, paused_thread).map(|i| &stack[i]));
                        match frame {
                            Some(f) => match eval_debug_expr(&expr, &f.args, &f.locals) {
                                Ok(value) => writer.response(
                                    request_seq,
                                    &command,
                                    true,
                                    &format!(
                                        "{{\"result\":\"{}\",\"variablesReference\":0}}",
                                        dap_escape(&value)
                                    ),
                                ),
                                Err(e) => writer.response(
                                    request_seq,
                                    &command,
                                    false,
                                    &format!(
                                        "{{\"error\":{{\"id\":2,\"format\":\"{}\"}}}}",
                                        dap_escape(&e)
                                    ),
                                ),
                            },
                            None => writer.response(
                                request_seq,
                                &command,
                                false,
                                "{\"error\":{\"id\":2,\"format\":\"no frame to evaluate in\"}}",
                            ),
                        }
                    }
                    "setVariable" => {
                        let name = args
                            .get("name")
                            .and_then(|v| v.as_str())
                            .unwrap_or("")
                            .to_string();
                        let value = args
                            .get("value")
                            .and_then(|v| v.as_str())
                            .unwrap_or("")
                            .to_string();
                        let known =
                            paused_at
                                .as_ref()
                                .and_then(|(file_idx, fn_name, line, is_exit)| {
                                    if *is_exit {
                                        return None;
                                    }
                                    info.settable
                                        .get(&(*file_idx, fn_name.clone(), *line))
                                        .and_then(|vars| {
                                            vars.iter()
                                                .find(|(n, _)| n == &name)
                                                .map(|(_, kind)| kind.clone())
                                        })
                                });
                        match known {
                            Some(kind) => {
                                let valid = match kind.as_str() {
                                    "int" => value.parse::<i64>().is_ok(),
                                    "bool" => matches!(
                                        value.as_str(),
                                        "true" | "false"
                                    ),
                                    "float" => value
                                        .parse::<f64>()
                                        .map(|v| v.is_finite())
                                        .unwrap_or(false),
                                    _ => true,
                                };
                                if valid {
                                    pending_sets
                                        .push((name, value.clone()));
                                    writer.response(
                                        request_seq,
                                        &command,
                                        true,
                                        &format!(
                                            "{{\"value\":\"{}\",\"variablesReference\":0}}",
                                            dap_escape(&value)
                                        ),
                                    );
                                } else {
                                    writer.response(
                                        request_seq,
                                        &command,
                                        false,
                                        &format!(
                                            "{{\"error\":{{\"id\":4,\"format\":\"invalid {} value `{}`\"}}}}",
                                            kind,
                                            dap_escape(&value)
                                        ),
                                    );
                                }
                            }
                            None => writer.response(
                                request_seq,
                                &command,
                                false,
                                &format!(
                                    "{{\"error\":{{\"id\":4,\"format\":\"`{}` is not a mutable Int/Float/Bool/String local, parameter or field at this pause\"}}}}",
                                    dap_escape(&name)
                                ),
                            ),
                        }
                    }
                    "continue" | "next" | "stepIn" | "stepOut" | "pause" => {
                        let depth = thread_depth(&stack, paused_thread);
                        mode = match command.as_str() {
                            "continue" => RunMode::Continue,
                            "next" => RunMode::Next(paused_thread, depth),
                            "stepIn" => RunMode::Step,
                            "stepOut" => RunMode::Finish(paused_thread, depth),
                            _ => RunMode::Step,
                        };
                        if matches!(command.as_str(), "next" | "stepIn") {
                            if let Some(f) =
                                thread_top_idx(&stack, paused_thread).map(|i| &stack[i])
                            {
                                if f.locals.is_empty() {
                                    skip_first_line = Some((f.name.clone(), f.cur_line));
                                }
                            }
                        }
                        writer.response(
                            request_seq,
                            &command,
                            true,
                            "{\"allThreadsContinued\":true}",
                        );
                        if paused && pending_release {
                            paused = false;
                            pending_release = false;
                            writer.event(
                                "continued",
                                &format!(
                                    "{{\"threadId\":{paused_thread},\"allThreadsContinued\":true}}"
                                ),
                            );
                            if let Some(stdin) = child_in.as_mut() {
                                for (name, value) in &pending_sets {
                                    let _ = writeln!(stdin, "set\t{name}\t{value}");
                                }
                                let _ = stdin.write_all(b"go\n");
                                let _ = stdin.flush();
                            }
                            pending_sets.clear();
                            if paused_on_exit {
                                paused_on_exit = false;
                                if let Some((_, fn_name, _, _)) = &paused_at {
                                    let fn_name = fn_name.clone();
                                    pop_exit_frame(&mut stack, paused_thread, &fn_name);
                                }
                            }
                            paused_at = None;
                        }
                    }
                    "disconnect" | "terminate" => {
                        writer.response(request_seq, &command, true, "{}");
                        if let Some(c) = child.as_mut() {
                            let _ = c.kill();
                        }
                        return ExitCode::SUCCESS;
                    }
                    other => {
                        writer.response(
                            request_seq,
                            other,
                            false,
                            &format!(
                                "{{\"error\":{{\"id\":3,\"format\":\"unsupported request: {}\"}}}}",
                                dap_escape(other)
                            ),
                        );
                    }
                }
                let _ = configured;
            }
            Err(mpsc::RecvTimeoutError::Timeout) => {}
            Err(mpsc::RecvTimeoutError::Disconnected) => {
                if let Some(c) = child.as_mut() {
                    let _ = c.kill();
                }
                return ExitCode::SUCCESS;
            }
        }
        if !progressed && child_done && child.is_some() {
            // Stay alive for disconnect; the client drives exit.
            std::thread::sleep(std::time::Duration::from_millis(10));
        }
        let _ = exit_code;
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn event_round_trip_shapes() {
        let ev = parse_event("@@YEVTRACE@@\tenter\touter\t3\t0\tn=20\ts=\"a\\tb\"")
            .expect("enter parses");
        assert_eq!(ev.kind, EventKind::Enter);
        assert_eq!(ev.fn_name, "outer");
        assert_eq!(ev.line, 3);
        assert_eq!(ev.vars[0], ("n".to_string(), "20".to_string()));
        assert_eq!(ev.vars[1].1, "\"a\tb\"");
        let ev = parse_event("@@YEVDBG@@\tline\tf\t7\t0\ttotal=42").unwrap();
        assert_eq!(ev.kind, EventKind::Line);
        assert_eq!(ev.thread_id, 1);
        // Closure27-e: tid is identity, not a variable.
        let ev = parse_event("@@YEVTRACE@@\tenter\twork\t3\t0\ttid=4242\tn=20").unwrap();
        assert_eq!(ev.thread_id, 4242);
        assert_eq!(ev.vars, vec![("n".to_string(), "20".to_string())]);
        assert!(parse_event("ordinary output").is_none());
        assert!(parse_event("@@YEVTRACE@@ enter f 1").is_none());
    }

    #[test]
    fn condition_evaluation() {
        let vars = vec![
            ("i".to_string(), "3".to_string()),
            ("name".to_string(), "\"bob\"".to_string()),
        ];
        assert!(eval_condition(
            &("i".into(), ">=".into(), "3".into()),
            &vars
        ));
        assert!(!eval_condition(
            &("i".into(), "==".into(), "2".into()),
            &vars
        ));
        assert!(eval_condition(
            &("name".into(), "==".into(), "bob".into()),
            &vars
        ));
        assert!(!eval_condition(
            &("missing".into(), "==".into(), "1".into()),
            &vars
        ));
    }
}
