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
//! Boundaries (documented in docs/deepen8-debugger.md): free
//! functions only (methods, generic, async and
//! reference-returning functions are reported as skipped);
//! statements inside expression-position blocks/match arms/
//! closures get no line event; values render for scalars,
//! String, Char, List<scalar>, Option<scalar>, tuples of
//! renderable elements and structs one field level deep —
//! anything else renders as `<Type>` rather than a fake value.

use crate::ast::*;
use crate::diag::Span;
use crate::{lexer, parser};
use std::collections::{HashMap, HashSet};
use std::io::{BufRead, Write};
use std::process::ExitCode;

pub const TRACE_MARKER: &str = "@@YEVTRACE@@";
pub const LINE_MARKER: &str = "@@YEVDBG@@";

#[derive(Clone, Copy, PartialEq, Eq)]
pub enum Mode {
    Trace,
    Debug,
}

pub struct Instrumented {
    pub prog: Program,
    pub traced: Vec<String>,
    pub skipped: Vec<String>,
    /// (file index, function, line) for every statement that got
    /// a line event (debug mode), for breakpoint validation.
    pub lines: Vec<(usize, String, usize)>,
    /// Mutable scalar locals `set` can assign, keyed by
    /// (file index, function, line): (name, "int"|"bool"|"string").
    pub settable: HashMap<(usize, String, usize), Vec<(String, String)>>,
}

struct Ctx {
    prefix: String,
    mode: Mode,
    line_offset: usize,
    fns: HashMap<String, (Vec<TypeExpr>, TypeExpr, bool)>, // params, ret, generic
    structs: HashMap<String, Vec<(String, TypeExpr)>>,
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
                        place: name_expr(span, &var.name),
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
            ExprKind::Try(inner) => match self.infer(inner, scope)? {
                TypeExpr::Result(ok, _, _) => Some(*ok),
                TypeExpr::Option(t, _) => Some(*t),
                _ => None,
            },
            _ => None,
        }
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

fn settable_vars(scope: &[Vec<VarInfo>]) -> Vec<VarInfo> {
    visible_vars(scope)
        .into_iter()
        .filter(|v| {
            v.mutable
                && matches!(&v.ty, Some(TypeExpr::Named(n, _))
                    if matches!(n.as_str(), "Int" | "Bool" | "String"))
        })
        .collect()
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
            let vars = visible_vars(scope);
            stmts.push(self.marker_stmt(span, LINE_MARKER, "line", fn_name, line, file_idx, &vars));
            let settable = settable_vars(scope);
            if !settable.is_empty() {
                let entry = self
                    .settable
                    .entry((file_idx, fn_name.to_string(), line))
                    .or_default();
                for v in &settable {
                    let kind = match &v.ty {
                        Some(TypeExpr::Named(n, _)) if n == "Int" => "int",
                        Some(TypeExpr::Named(n, _)) if n == "Bool" => "bool",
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
        let out = Block {
            stmts,
            tail: block.tail.clone(),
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
                cond: cond.clone(),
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
                cond: cond.clone(),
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
                    from: from.clone(),
                    to: to.clone(),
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
                    iter: iter.clone(),
                    body,
                    label: label.clone(),
                }
            }
            other => other.clone(),
        }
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
            _ => {}
        }
    }
    let mut ctx = Ctx {
        prefix: prefix.clone(),
        mode,
        line_offset,
        fns,
        structs,
        lines: Vec::new(),
        settable: HashMap::new(),
    };
    let mut items: Vec<Item> = Vec::new();
    let mut traced = Vec::new();
    let mut skipped = Vec::new();
    for item in &prog.items {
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
        let orig_name = format!("{prefix}orig_{}", f.name);
        if !f.type_params.is_empty()
            || f.is_async
            || matches!(f.ret, TypeExpr::Ref(..))
            || f.name.starts_with("__yev")
        {
            skipped.push(f.name.clone());
            items.push(item.clone());
            continue;
        }
        let span = f.span;
        let file_idx = span.line / line_offset.max(1);
        let def_line = span.line % line_offset.max(1);
        let param_vars: Vec<VarInfo> = f
            .params
            .iter()
            .map(|(name, ty, _)| VarInfo {
                name: name.clone(),
                ty: Some(ty.clone()),
                mutable: false,
            })
            .collect();

        // Original body, line-instrumented in debug mode.
        let mut orig = f.clone();
        orig.name = orig_name.clone();
        if mode == Mode::Debug {
            let mut scope: Vec<Vec<VarInfo>> = vec![param_vars.clone()];
            orig.body = ctx.instrument_block(&f.body, &f.name, file_idx, &mut scope);
        }
        items.push(Item::Fn(orig));

        // Wrapper: enter event (+wait), call, exit event (+wait).
        let mut stmts: Vec<Stmt> = Vec::new();
        stmts.push(ctx.marker_stmt(
            span,
            TRACE_MARKER,
            "enter",
            &f.name,
            def_line,
            file_idx,
            &param_vars,
        ));
        if mode == Mode::Debug {
            stmts.extend(ctx.wait_stmts(span, &[]));
        }
        let args: Vec<Expr> = f
            .params
            .iter()
            .map(|(name, _, _)| name_expr(span, name))
            .collect();
        let result_name = format!("{prefix}result");
        stmts.push(Stmt::Let {
            name: result_name.clone(),
            span,
            mutable: false,
            ty: None,
            value: call(span, &orig_name, args),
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
        stmts.push(Stmt::Expr(call(
            span,
            "println",
            vec![concat(span, exit_parts)],
        )));
        if mode == Mode::Debug {
            stmts.extend(ctx.wait_stmts(span, &[]));
        }
        stmts.push(Stmt::Return(Some(name_expr(span, &result_name)), span));
        items.push(Item::Fn(FnDecl {
            annotations: Vec::new(),
            defaults: Vec::new(),
            requires: Vec::new(),
            ensures: Vec::new(),
            generator: GeneratorKind::None,
            vis: None,
            is_final: false,
            is_override: false,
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
            "yevc: not traced (generic/async/reference-returning): {}",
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
        // Apply the event to the frame stack.
        let depth = match ev.kind {
            EventKind::Enter => {
                println!(
                    "{}> {}({}) ({}:{})",
                    "  ".repeat(stack.len()),
                    ev.fn_name,
                    fmt_vars(&ev.vars),
                    file_label(ev.file_idx),
                    ev.line
                );
                stack.push(Frame {
                    id: next_frame_id,
                    name: ev.fn_name.clone(),
                    file_idx: ev.file_idx,
                    def_line: ev.line,
                    cur_line: ev.line,
                    args: ev.vars.clone(),
                    locals: Vec::new(),
                    return_value: None,
                });
                next_frame_id += 1;
                stack.len()
            }
            EventKind::Line => {
                if let Some(frame) = stack.last_mut() {
                    frame.cur_line = ev.line;
                    frame.locals = ev.vars.clone();
                }
                stack.len()
            }
            EventKind::Exit => {
                let ret = ev
                    .vars
                    .iter()
                    .find(|(n, _)| n == "return")
                    .map(|(_, v)| v.clone());
                if let Some(frame) = stack.last_mut() {
                    frame.return_value = ret.clone();
                }
                println!(
                    "{}< {}{}",
                    "  ".repeat(stack.len().saturating_sub(1)),
                    ev.fn_name,
                    match &ret {
                        Some(v) => format!(" = {v}"),
                        None => String::new(),
                    }
                );
                stack.len()
            }
        };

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
                    EventKind::Line => bp.line == Some((ev.file_idx, ev.line)),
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
                    Some("set") => {
                        match (parts.get(1), parts.get(2)) {
                            (Some(name), Some(_)) => {
                                let value = parts[2..].join(" ");
                                if ev.kind != EventKind::Line {
                                    println!("set is only available at a line pause (locals are live there)");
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
                                        "`{name}` is not a mutable Int/Bool/String local at this line"
                                    ),
                                }
                                }
                            }
                            _ => println!("usage: set <var> <value>"),
                        }
                    }
                    Some("p" | "print") => match (parts.get(1), frame) {
                        (Some(name), Some(f)) => {
                            let found = f
                                .locals
                                .iter()
                                .chain(f.args.iter())
                                .find(|(n, _)| n == name);
                            match found {
                                Some((n, v)) => println!("{n} = {v}"),
                                None => println!(
                                    "no variable `{name}` in frame {} (locals: {})",
                                    f.name,
                                    fmt_vars(&f.locals)
                                ),
                            }
                        }
                        _ => println!("usage: print <var>"),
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
