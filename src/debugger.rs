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
//! reference-returning, generator and variadic functions,
//! generator methods, and generic functions whose type
//! parameter appears only in the return type are reported
//! as skipped.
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
//! renderable elements and structs one field level deep —
//! anything else renders as `<Type>` rather than a fake value.
//! Closure15: the event stream is serialized across threads.
//! Every marker emission (and, in debug mode, the wait for the
//! host's `go`) runs under a token-channel lock spliced into
//! the instrumented program, so events from spawned threads
//! cannot interleave on a line or race reading the host
//! command channel; a paused thread holds the lock, so other
//! threads stop at their next event (all-threads-stopped at
//! event boundaries, as DAP reports). There is still no
//! per-thread identity in events (the language has no
//! thread-id surface), so the host stack is the serialized
//! event order, not a per-thread stack, and non-instrumented
//! program output can still interleave with markers. Remote
//! debugging is DAP over TCP on loopback only
//! (`yevc dap --listen 127.0.0.1:<port>`); device debugging
//! stays with the final phone stage. Closure16: generic
//! (type parameters inferable from parameters) and async
//! free functions wrap like plain ones (generic values
//! render as `<T>`); methods instrument in place in debug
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
//! methods included; the exit carries no return value,
//! which a defer cannot see). Closure18: generic, async,
//! reference-returning and variadic methods instrument
//! in place in debug and trace/profile like plain
//! methods (no wrapper, so no calling convention to
//! reproduce); generator methods stay skipped by name.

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
    fns: HashMap<String, (Vec<TypeExpr>, TypeExpr, bool)>, // params, ret, generic
    structs: HashMap<String, Vec<(String, TypeExpr)>>,
    /// Generic structs and enums (closure16): type
    /// parameters plus fields/variants, so a match pattern
    /// binding's type can be derived from the scrutinee
    /// type (snapshot rendering and `set` on the binding).
    generic_structs: HashMap<String, (Vec<String>, Vec<(String, TypeExpr)>)>,
    enums: HashMap<String, (Vec<String>, Vec<(String, Vec<TypeExpr>)>)>,
    lines: Vec<(usize, String, usize)>,
    settable: HashMap<(usize, String, usize), Vec<(String, String)>>,
}

#[derive(Clone)]
struct VarInfo {
    name: String,
    ty: Option<TypeExpr>,
    mutable: bool,
}

fn named(name: &str, span: Span) -> TypeExpr {
    TypeExpr::Named(name.to_string(), span)
}

fn type_name(ty: &TypeExpr) -> String {
    match ty {
        TypeExpr::Named(n, _) => n.clone(),
        TypeExpr::Option(t, _) => format!("Option<{}>", type_name(t)),
        TypeExpr::Result(a, b, _) => {
            format!("Result<{}, {}>", type_name(a), type_name(b))
        }
        TypeExpr::List(t, _) => format!("List<{}>", type_name(t)),
        TypeExpr::Tuple(ts, _) => format!(
            "({})",
            ts.iter().map(type_name).collect::<Vec<_>>().join(", ")
        ),
        TypeExpr::Generic(n, args, _) => format!(
            "{}<{}>",
            n,
            args.iter().map(type_name).collect::<Vec<_>>().join(", ")
        ),
        TypeExpr::Fn(_, _, _) => "fn".to_string(),
        TypeExpr::Ref(m, t, _) => {
            format!("&{}{}", if *m { "mut " } else { "" }, type_name(t))
        }
    }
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
    var out = "";
    var i = 0;
    while i < s.len() {{
        let ch = s.slice(i, i + 1);
        if ch == "\n" {{ out += "\\n"; }}
        else if ch == "\t" {{ out += "\\t"; }}
        else if ch == "\r" {{ out += "\\r"; }}
        else if ch == "\\" {{ out += "\\\\"; }}
        else {{ out += ch; }}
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
    if s.len() > 0 && s.slice(0, 1) == "-" {{ neg = true; i = 1; }}
    while i < s.len() {{
        let d = s.slice(i, i + 1);
        var digit = 0 - 1;
        if d == "0" {{ digit = 0; }} else if d == "1" {{ digit = 1; }}
        else if d == "2" {{ digit = 2; }} else if d == "3" {{ digit = 3; }}
        else if d == "4" {{ digit = 4; }} else if d == "5" {{ digit = 5; }}
        else if d == "6" {{ digit = 6; }} else if d == "7" {{ digit = 7; }}
        else if d == "8" {{ digit = 8; }} else if d == "9" {{ digit = 9; }}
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
    if s.len() > 0 && s.slice(0, 1) == "-" {{ neg = true; i = 1; }}
    else if s.len() > 0 && s.slice(0, 1) == "+" {{ i = 1; }}
    var seen_dot = false;
    var scale = 1.0;
    var exp = 0;
    var exp_neg = false;
    var in_exp = false;
    while i < s.len() {{
        let d = s.slice(i, i + 1);
        if d == "." && !seen_dot && !in_exp {{ seen_dot = true; i = i + 1; }}
        else if (d == "e" || d == "E") && !in_exp {{
            in_exp = true;
            i = i + 1;
            if i < s.len() && s.slice(i, i + 1) == "-" {{ exp_neg = true; i = i + 1; }}
            else if i < s.len() && s.slice(i, i + 1) == "+" {{ i = i + 1; }}
        }} else {{
            var digit = 0 - 1;
            if d == "0" {{ digit = 0; }} else if d == "1" {{ digit = 1; }}
            else if d == "2" {{ digit = 2; }} else if d == "3" {{ digit = 3; }}
            else if d == "4" {{ digit = 4; }} else if d == "5" {{ digit = 5; }}
            else if d == "6" {{ digit = 6; }} else if d == "7" {{ digit = 7; }}
            else if d == "8" {{ digit = 8; }} else if d == "9" {{ digit = 9; }}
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
    if reply.len() < want.len() {{ return false; }}
    return reply.slice(0, want.len()) == want;
}}
fn {p}set_rest(reply: &String, name: &String) -> String {{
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

impl Ctx {
    /// Expression rendering `base` (of type `ty`) to a String.
    /// `base_is_ref` says `base` already has reference type, so
    /// helpers taking `&T` receive it directly. Rendering never
    /// moves the value: Strings/lists/options go through `&`.
    fn render(&self, span: Span, base: Expr, ty: &TypeExpr, base_is_ref: bool) -> Expr {
        let p = &self.prefix;
        let by_ref = |e: Expr| if base_is_ref { e } else { ref_expr(span, e) };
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
                None => str_expr(span, format!("<{n}>")),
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
                    None => str_expr(span, format!("<{}>", type_name(ty))),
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
                    None => str_expr(span, format!("<{}>", type_name(ty))),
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
            _ => str_expr(span, format!("<{}>", type_name(ty))),
        }
    }

    /// Render a struct field / tuple element: one level only, so
    /// nested structs and containers-of-structs stay `<Type>`
    /// instead of recursing (and instead of moving a field out).
    fn render_field(&self, span: Span, base: Expr, ty: &TypeExpr) -> Expr {
        match ty {
            TypeExpr::Named(n, _) if !is_scalar(ty) && n != "String" && n != "Unit" => {
                str_expr(span, format!("<{n}>"))
            }
            _ => self.render(span, base, ty, false),
        }
    }

    fn render_var(&self, span: Span, var: &VarInfo) -> Expr {
        match &var.ty {
            Some(ty) => self.render(span, name_expr(span, &var.name), ty, false),
            None => str_expr(span, "?".into()),
        }
    }

    /// `println("<marker>\t<kind>\t<fn>\t<line>\t<fileidx>[\t<name>=<val>...]")`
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
        let mut parts = vec![str_expr(
            span,
            format!("{marker}\t{kind}\t{fn_name}\t{line}\t{file_idx}"),
        )];
        for var in vars {
            parts.push(str_expr(span, format!("\t{}=", var.name)));
            parts.push(self.render_var(span, var));
        }
        Stmt::Expr(call(span, "println", vec![concat(span, parts)]))
    }

    /// Event-stream lock (closure15): marker emission and the
    /// debug wait are atomic across threads. The lock is only
    /// held around the marker/wait pair, never across user
    /// code, so nested events cannot deadlock on it.
    fn lock_stmt(&self, span: Span) -> Stmt {
        Stmt::Expr(call(span, &format!("{}lock", self.prefix), Vec::new()))
    }
    fn unlock_stmt(&self, span: Span) -> Stmt {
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
                            let mut parts = var.name.split('.');
                            let base = parts.next().unwrap_or(&var.name);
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
        vec![Stmt::If {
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
        }]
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
                    if let Some((_, ret, generic)) = self.fns.get(n) {
                        if *generic {
                            return None;
                        }
                        return Some(ret.clone());
                    }
                    match n.as_str() {
                        "to_string" | "input" | "arg" | "char_string" | "byte_string" => {
                            Some(named("String", span))
                        }
                        "arg_count" | "time_ms" | "monotonic_ms" | "toInt" => {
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
                Some((_, ret, false)) => Some(ret.clone()),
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
            Pattern::Variant(head, names) => {
                let payloads = self.variant_payload_types(head, scrut_ty);
                for (index, name) in names.iter().enumerate() {
                    out.push((
                        name.clone(),
                        payloads
                            .as_ref()
                            .and_then(|payloads| payloads.get(index).cloned()),
                    ));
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

impl Ctx {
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
            ty: &Option<TypeExpr>,
            depth: usize,
        ) {
            if depth > 4 {
                return;
            }
            if let Some(TypeExpr::Named(struct_name, _)) = ty {
                if let Some(fields) = ctx.structs.get(struct_name) {
                    for (field, field_ty) in fields {
                        let name = format!("{prefix}.{field}");
                        if is_settable_ty(&Some(field_ty.clone())) {
                            out.push(VarInfo {
                                name: name.clone(),
                                ty: Some(field_ty.clone()),
                                mutable: true,
                            });
                        }
                        expand(ctx, out, &name, &Some(field_ty.clone()), depth + 1);
                    }
                }
            }
        }
        let mut out: Vec<VarInfo> = Vec::new();
        for var in visible_vars(scope) {
            if !var.mutable {
                continue;
            }
            if is_settable_ty(&var.ty) {
                out.push(var.clone());
            }
            expand(self, &mut out, &var.name, &var.ty, 1);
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
                        });
                    }
                    Stmt::LetTuple { names, mutable, .. } => {
                        for n in names {
                            scope.last_mut().expect("frame").push(VarInfo {
                                name: n.clone(),
                                ty: None,
                                mutable: *mutable,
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
                    });
                }
                Stmt::LetTuple { names, mutable, .. } => {
                    for n in names {
                        scope.last_mut().expect("frame").push(VarInfo {
                            name: n.clone(),
                            ty: None,
                            mutable: *mutable,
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
            } => Stmt::If {
                cond: self.instrument_expr(cond, fn_name, file_idx, scope),
                then: self.instrument_block(then, fn_name, file_idx, scope),
                els: els.as_ref().map(|e| {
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
                }),
                span: *span,
            },
            Stmt::While {
                cond,
                body,
                span,
                label,
                ..
            } => Stmt::While {
                is_loop: false,
                invariants: Vec::new(),
                variant: None,
                cond: self.instrument_expr(cond, fn_name, file_idx, scope),
                body: self.instrument_block(body, fn_name, file_idx, scope),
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
                ..
            } => {
                scope.push(vec![VarInfo {
                    name: name.clone(),
                    ty: Some(named("Int", *span)),
                    mutable: false,
                }]);
                let body = self.instrument_block(body, fn_name, file_idx, scope);
                scope.pop();
                Stmt::For {
                    invariants: Vec::new(),
                    variant: None,
                    name: name.clone(),
                    span: *span,
                    from: self.instrument_expr(from, fn_name, file_idx, scope),
                    to: self.instrument_expr(to, fn_name, file_idx, scope),
                    inclusive: *inclusive,
                    body,
                    label: label.clone(),
                }
            }
            Stmt::ForEach {
                name,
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
                let iter = self.instrument_expr(iter, fn_name, file_idx, scope);
                scope.push(vec![VarInfo {
                    name: name.clone(),
                    ty: elem_ty,
                    mutable: false,
                }]);
                let body = self.instrument_block(body, fn_name, file_idx, scope);
                scope.pop();
                Stmt::ForEach {
                    invariants: Vec::new(),
                    variant: None,
                    name: name.clone(),
                    span: *span,
                    iter,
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
                let scrut = self.instrument_expr(scrut, fn_name, file_idx, scope);
                let mut new_arms = Vec::new();
                for arm in arms {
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
                        frame.push(VarInfo { name, ty, mutable });
                    }
                    let shadow_decls: Vec<Stmt> = frame
                        .iter()
                        .filter(|var| var.mutable)
                        .map(|var| Stmt::Let {
                            name: var.name.clone(),
                            span: arm.span,
                            mutable: true,
                            ty: var.ty.clone(),
                            value: name_expr(arm.span, &var.name),
                        })
                        .collect();
                    scope.push(frame);
                    let guard = arm
                        .guard
                        .as_ref()
                        .map(|g| self.instrument_expr(g, fn_name, file_idx, scope));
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
                    new_arms.push(Arm {
                        pattern: arm.pattern.clone(),
                        guard,
                        body,
                        span: arm.span,
                    });
                }
                ExprKind::Match(Box::new(scrut), new_arms)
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
                // Closure12: in debug mode closure parameters
                // are shadowed by mutable copies (same trick
                // as function parameters), so `set <param>`
                // and `set <param>.field` work at pauses
                // inside the closure. Reference parameters
                // keep their name and stay unsettable.
                let debug = self.mode == Mode::Debug;
                let shadowed =
                    |ty: &Option<TypeExpr>| debug && !matches!(ty, Some(TypeExpr::Ref(..)));
                scope.push(
                    params
                        .iter()
                        .map(|(name, ty, _)| VarInfo {
                            name: name.clone(),
                            ty: ty.clone(),
                            mutable: shadowed(ty),
                        })
                        .collect(),
                );
                let shadow_decls: Vec<Stmt> = params
                    .iter()
                    .filter(|(_, ty, _)| shadowed(ty))
                    .map(|(name, ty, _)| Stmt::Let {
                        name: name.clone(),
                        span,
                        mutable: true,
                        ty: ty.clone(),
                        value: name_expr(span, &format!("{}param_{name}", self.prefix)),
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
                ExprKind::Lambda {
                    params: params
                        .iter()
                        .map(|(name, ty, pspan)| {
                            if shadowed(ty) {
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
            ExprKind::If(cond, then, els) => ExprKind::If(
                Box::new(self.instrument_expr(cond, fn_name, file_idx, scope)),
                self.instrument_block(then, fn_name, file_idx, scope),
                self.instrument_block(els, fn_name, file_idx, scope),
            ),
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
    let mut fns: HashMap<String, (Vec<TypeExpr>, TypeExpr, bool)> = HashMap::new();
    let mut structs: HashMap<String, Vec<(String, TypeExpr)>> = HashMap::new();
    let mut generic_structs: HashMap<String, (Vec<String>, Vec<(String, TypeExpr)>)> =
        HashMap::new();
    let mut enums: HashMap<String, (Vec<String>, Vec<(String, Vec<TypeExpr>)>)> = HashMap::new();
    for item in &prog.items {
        match item {
            Item::Fn(f) => {
                fns.insert(
                    f.name.clone(),
                    (
                        f.params.iter().map(|(_, t, _)| t.clone()).collect(),
                        f.ret.clone(),
                        !f.type_params.is_empty(),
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
    let mut ctx = Ctx {
        prefix: prefix.clone(),
        mode,
        line_offset,
        fns,
        structs,
        generic_structs,
        enums,
        lines: Vec::new(),
        settable: HashMap::new(),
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
             -> FnDecl {
                let mut covered = f.clone();
                let label = format!("{owner}::{}", f.name);
                let wanted = only.is_none_or(|set| set.contains(&label) || set.contains(&f.name));
                if !wanted || f.name.starts_with("__yev") {
                    return covered;
                }
                let file_idx = f.span.line / line_offset.max(1);
                if root_only && file_idx != 0 {
                    return covered;
                }
                if f.body.stmts.is_empty() && f.body.tail.is_none() {
                    return covered;
                }
                let debug = mode == Mode::Debug;
                // Coverage instruments the body in place.
                // Closure18: debug/trace do too for
                // generic, async, reference-returning and
                // variadic methods -- in-place
                // instrumentation needs no wrapper, so
                // none of those calling conventions has to
                // be reproduced (generic values render as
                // `<T>`, an async method's enter/line
                // events fire when its body runs, a
                // variadic parameter renders as its list).
                // Generator methods stay skipped by name:
                // their body runs on the generator thread
                // across yields, so a debug wait there
                // would park the producer while the host
                // waits for the consumer.
                if f.name.starts_with("__yev")
                    || ((debug || trace) && f.generator != GeneratorKind::None)
                {
                    if (debug || trace) && !f.name.starts_with("__yev") {
                        skipped.push(label);
                    }
                    return covered;
                }
                let prefix = ctx.prefix.clone();
                let shadowed = |name: &str, ty: &TypeExpr| {
                    debug && name != "self" && !matches!(ty, TypeExpr::Ref(..))
                };
                let param_vars: Vec<VarInfo> = f
                    .params
                    .iter()
                    .map(|(name, ty, _)| VarInfo {
                        name: name.clone(),
                        ty: Some(ty.clone()),
                        mutable: shadowed(name, ty),
                    })
                    .collect();
                let mut scope: Vec<Vec<VarInfo>> = vec![param_vars.clone()];
                let mut body = if trace {
                    f.body.clone()
                } else {
                    ctx.instrument_block(&f.body, &label, file_idx, &mut scope)
                };
                if trace {
                    // Enter now, exit deferred: defer runs
                    // on early return and tail expression
                    // alike, so every enter pairs with an
                    // exit. No return value (a defer
                    // cannot see it) and no wait.
                    let def_line = f.span.line % line_offset.max(1);
                    let mut stmts: Vec<Stmt> = Vec::new();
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
                    stmts.push(Stmt::Expr(expr(
                        f.span,
                        ExprKind::Defer(Block {
                            stmts: vec![
                                ctx.lock_stmt(f.span),
                                ctx.marker_stmt(
                                    f.span,
                                    TRACE_MARKER,
                                    "exit",
                                    &label,
                                    def_line,
                                    file_idx,
                                    &[],
                                ),
                                ctx.unlock_stmt(f.span),
                            ],
                            tail: None,
                            span: f.span,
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
                            if shadowed(name, ty) {
                                (format!("{prefix}param_{name}"), ty.clone(), *pspan)
                            } else {
                                (name.clone(), ty.clone(), *pspan)
                            }
                        })
                        .collect();
                    let def_line = f.span.line % line_offset.max(1);
                    let mut stmts: Vec<Stmt> = f
                        .params
                        .iter()
                        .filter(|(name, ty, _)| shadowed(name, ty))
                        .map(|(name, ty, _)| Stmt::Let {
                            name: name.clone(),
                            span: f.span,
                            mutable: true,
                            ty: Some(ty.clone()),
                            value: name_expr(f.span, &format!("{prefix}param_{name}")),
                        })
                        .collect();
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
                    let settable = ctx.settable_vars(&[param_vars.clone()]);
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
                    stmts.extend(body.stmts);
                    body.stmts = stmts;
                    traced.push(label);
                }
                covered.body = body;
                covered
            };
            match item {
                Item::Impl(impl_decl) => {
                    let mut covered = impl_decl.clone();
                    covered.methods = impl_decl
                        .methods
                        .iter()
                        .map(|m| {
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
                    for method in covered.methods.iter_mut() {
                        if !method.is_abstract {
                            method.decl = instrument_method(
                                &mut ctx,
                                &mut traced,
                                &mut skipped,
                                &class_decl.name,
                                &method.decl.clone(),
                            );
                        }
                    }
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
        let wanted = only.is_none_or(|set| set.contains(&f.name));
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
                })
                .collect();
            let mut covered = f.clone();
            let mut scope: Vec<Vec<VarInfo>> = vec![param_vars];
            covered.body = ctx.instrument_block(&f.body, &f.name, file_idx, &mut scope);
            items.push(Item::Fn(covered));
            traced.push(f.name.clone());
            continue;
        }
        let orig_name = format!("{prefix}orig_{}", f.name);
        // Closure16: generic and async free functions wrap
        // too. The wrapper carries the same type
        // parameters and calls the renamed original, whose
        // type arguments infer from the wrapper's
        // parameters -- so a type parameter that appears
        // only in the return type cannot infer and stays
        // skipped, by name. An async wrapper awaits the
        // original. Reference-returning, generator and
        // variadic functions stay skipped: the wrapper
        // cannot reproduce their calling convention.
        let generic_inferable = f.type_params.iter().all(|(name, _)| {
            let one: HashSet<String> = [name.clone()].into_iter().collect();
            f.params.iter().any(|(_, ty, _)| mentions_param(ty, &one))
        });
        if !generic_inferable
            || matches!(f.ret, TypeExpr::Ref(..))
            || f.name.starts_with("__yev")
            || f.generator != GeneratorKind::None
            || f.variadic
        {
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
        // line pauses. Reference parameters keep their
        // name and are not settable.
        let debug = mode == Mode::Debug;
        let param_vars: Vec<VarInfo> = f
            .params
            .iter()
            .map(|(name, ty, _)| VarInfo {
                name: name.clone(),
                ty: Some(ty.clone()),
                mutable: debug && !matches!(ty, TypeExpr::Ref(..)),
            })
            .collect();
        let shadow_params = |f: &FnDecl| -> Vec<(String, TypeExpr, Span)> {
            f.params
                .iter()
                .map(|(name, ty, pspan)| {
                    if debug && !matches!(ty, TypeExpr::Ref(..)) {
                        (format!("{prefix}param_{name}"), ty.clone(), *pspan)
                    } else {
                        (name.clone(), ty.clone(), *pspan)
                    }
                })
                .collect()
        };
        let shadow_decls = |f: &FnDecl| -> Vec<Stmt> {
            if !debug {
                return Vec::new();
            }
            f.params
                .iter()
                .filter(|(_, ty, _)| !matches!(ty, TypeExpr::Ref(..)))
                .map(|(name, ty, _)| Stmt::Let {
                    name: name.clone(),
                    span,
                    mutable: true,
                    ty: Some(ty.clone()),
                    value: name_expr(span, &format!("{prefix}param_{name}")),
                })
                .collect()
        };

        // Original body, line-instrumented in debug mode.
        let mut orig = f.clone();
        orig.name = orig_name.clone();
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
            let settable = ctx.settable_vars(&[param_vars.clone()]);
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
            .map(|(name, _, _)| name_expr(span, name))
            .collect();
        let result_name = format!("{prefix}result");
        let call_expr = call(span, &orig_name, args);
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
            }]
        };
        // The exit marker renders a variable named `return`; bind
        // it by rendering the result variable under that label.
        let mut exit_parts = vec![str_expr(
            span,
            format!("{TRACE_MARKER}\texit\t{}\t{def_line}\t{file_idx}", f.name),
        )];
        if !is_unit {
            exit_parts.push(str_expr(span, "\treturn=".into()));
            exit_parts.push(ctx.render(span, name_expr(span, &result_name), &f.ret, false));
        }
        let _ = exit_vars;
        stmts.push(ctx.lock_stmt(span));
        stmts.push(Stmt::Expr(call(
            span,
            "println",
            vec![concat(span, exit_parts)],
        )));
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
    items.extend(parse_helpers(&prefix));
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
    let vars = parts
        .filter_map(|p| {
            let (k, v) = p.split_once('=')?;
            Some((k.to_string(), unescape(v)))
        })
        .collect();
    Some(Event {
        kind,
        fn_name,
        line: line_no,
        file_idx,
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
    /// Pause at the next line event at depth <= this, or on exit
    /// from this depth.
    Next(usize),
    /// Pause on exit from this depth (return value shown).
    Finish(usize),
    Initial,
}

struct Frame {
    id: usize,
    name: String,
    file_idx: usize,
    def_line: usize,
    cur_line: usize,
    args: Vec<(String, String)>,
    locals: Vec<(String, String)>,
    return_value: Option<String>,
}

/// Apply one event to the host frame stack, returning
/// (depth, entered_inferred). Free functions emit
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
fn apply_event(stack: &mut Vec<Frame>, next_frame_id: &mut usize, ev: &Event) -> (usize, bool) {
    let mut entered_inferred = false;
    match ev.kind {
        EventKind::Enter => {
            stack.push(Frame {
                id: *next_frame_id,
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
            if stack.last().is_none_or(|frame| frame.name != ev.fn_name) {
                if let Some(pos) = stack.iter().rposition(|frame| frame.name == ev.fn_name) {
                    stack.truncate(pos + 1);
                } else {
                    stack.push(Frame {
                        id: *next_frame_id,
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
            if let Some(frame) = stack.last_mut() {
                frame.cur_line = ev.line;
                frame.locals = ev.vars.clone();
            }
        }
        EventKind::Exit => {
            if stack.last().is_none_or(|frame| frame.name != ev.fn_name) {
                if let Some(pos) = stack.iter().rposition(|frame| frame.name == ev.fn_name) {
                    stack.truncate(pos + 1);
                }
            }
            let ret = ev
                .vars
                .iter()
                .find(|(n, _)| n == "return")
                .map(|(_, v)| v.clone());
            if let Some(frame) = stack.last_mut() {
                frame.return_value = ret;
            }
        }
    }
    (stack.len(), entered_inferred)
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
            "yevc: not traced (reference-returning/generator/variadic, generic methods, return-only type parameters): {}",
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
            println!("{}{raw}", "  ".repeat(stack.len()));
            continue;
        };
        // Apply the event to the frame stack (closure16:
        // shared reconciliation, so method frames without
        // an exit event pop when the caller resumes).
        if ev.kind == EventKind::Enter {
            println!(
                "{}> {}({}) ({}:{})",
                "  ".repeat(stack.len()),
                ev.fn_name,
                fmt_vars(&ev.vars),
                file_label(ev.file_idx),
                ev.line
            );
        }
        let (depth, entered_inferred) = apply_event(&mut stack, &mut next_frame_id, &ev);
        if ev.kind == EventKind::Exit {
            let ret = stack.last().and_then(|f| f.return_value.clone());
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
            let frame_vars: Vec<(String, String)> = match stack.last() {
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
                if let Some(frame) = stack.last() {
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
                    (RunMode::Next(d), EventKind::Line) if depth <= d => Some("next".to_string()),
                    (RunMode::Next(d), EventKind::Exit) if depth == d => {
                        Some("next (returning)".to_string())
                    }
                    (RunMode::Finish(d), EventKind::Exit) if depth == d => {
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
            let (cur_fn, cur_line, cur_file) = match stack.last() {
                Some(f) => (f.name.clone(), f.cur_line, f.file_idx),
                None => (ev.fn_name.clone(), ev.line, ev.file_idx),
            };
            let ret_note = match (&ev.kind, stack.last().and_then(|f| f.return_value.clone())) {
                (EventKind::Exit, Some(v)) => format!(", return value = {v}"),
                _ => String::new(),
            };
            println!(
                "paused at {cur_fn} ({}:{cur_line}) depth {depth} — {reason}{ret_note}",
                file_label(cur_file)
            );
            if cur_file == 0 {
                if let Some(src) = info.source.get(cur_line.saturating_sub(1)) {
                    println!("  {cur_line}: {}", src.trim());
                }
            }
            let mut selected = stack.len().saturating_sub(1);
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
                let frame = stack.get(selected);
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
                        mode = RunMode::Next(depth);
                        if ev.kind == EventKind::Enter {
                            skip_first_line = Some((cur_fn.clone(), cur_line));
                        }
                        break 'repl;
                    }
                    Some("fin" | "finish") => {
                        mode = RunMode::Finish(depth);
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
                        for (i, f) in stack.iter().enumerate() {
                            println!(
                                "  #{i} {}({}) at {}:{}{}",
                                f.name,
                                fmt_vars(&f.args),
                                file_label(f.file_idx),
                                f.cur_line,
                                if i == selected { "  <- selected" } else { "" }
                            );
                        }
                    }
                    Some("up") => {
                        if selected + 1 < stack.len() {
                            selected += 1;
                        }
                        if let Some(f) = stack.get(selected) {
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
                        if let Some(f) = stack.get(selected) {
                            println!(
                                "frame #{selected} {} at {}:{}",
                                f.name,
                                file_label(f.file_idx),
                                f.cur_line
                            );
                        }
                    }
                    Some("frame") => match parts.get(1).and_then(|s| s.parse::<usize>().ok()) {
                        Some(i) if i < stack.len() => {
                            selected = i;
                            let f = &stack[i];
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
                        println!("print (p) <var>, locals, args, stack (bt), up/down/frame <i>, list [line], watch <var>, set <var> <value>, quit (q)");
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
            stack.pop();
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
    _marker: std::marker::PhantomData<&'a ()>,
}

impl DapParser<'_> {
    fn parse(text: &str) -> Option<DapJson> {
        let mut parser = DapParser {
            chars: text.chars().collect(),
            pos: 0,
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
            let (depth, entered_inferred) = apply_event(&mut stack, &mut next_frame_id, &ev);
            // Pause decision, same rules as the REPL host.
            let mut reason: Option<&str> = None;
            let frame_vars: Vec<(String, String)> = match stack.last() {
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
                    (RunMode::Next(d), EventKind::Line) if depth <= d => Some("step"),
                    (RunMode::Next(d), EventKind::Exit) if depth == d => Some("step"),
                    (RunMode::Finish(d), EventKind::Exit) if depth == d => Some("step"),
                    _ => None,
                };
            }
            if skip_first_line.is_some() && reason.is_none() {
                skip_first_line = None;
            }
            if let Some(reason) = reason {
                paused = true;
                writer.event(
                    "stopped",
                    &format!(
                        "{{\"reason\":\"{reason}\",\"threadId\":1,\"allThreadsStopped\":true}}"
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
                    stack.pop();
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
                        writer.response(
                            request_seq,
                            &command,
                            true,
                            "{\"threads\":[{\"id\":1,\"name\":\"main\"}]}",
                        );
                    }
                    "stackTrace" => {
                        let frames: Vec<String> = stack
                            .iter()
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
                            .or_else(|| stack.last());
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
                        let depth = stack.len();
                        mode = match command.as_str() {
                            "continue" => RunMode::Continue,
                            "next" => RunMode::Next(depth),
                            "stepIn" => RunMode::Step,
                            "stepOut" => RunMode::Finish(depth),
                            _ => RunMode::Step,
                        };
                        if matches!(command.as_str(), "next" | "stepIn") {
                            if let Some(f) = stack.last() {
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
                                "{\"threadId\":1,\"allThreadsContinued\":true}",
                            );
                            if let Some(stdin) = child_in.as_mut() {
                                for (name, value) in &pending_sets {
                                    let _ = writeln!(stdin, "set\t{name}\t{value}");
                                }
                                let _ = stdin.write_all(b"go\n");
                                let _ = stdin.flush();
                            }
                            pending_sets.clear();
                            paused_at = None;
                            if paused_on_exit {
                                paused_on_exit = false;
                                stack.pop();
                            }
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
