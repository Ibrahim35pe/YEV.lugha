//! yev fmt: canonical formatting from the AST (M7).
//!
//! Comments are preserved: each comment is emitted, at the current
//! indent, just before the next item/statement that follows it in the
//! source. A comment trailing the last statement of a block therefore
//! moves to just before the next top-level item (its text is kept,
//! its exact position is not). Formatting is idempotent:
//! `fmt(fmt(x)) == fmt(x)` byte for byte, verified over every
//! `.yev` file in the repository by `tests/tools_wave/run_all.py`.
//!
//! One honest refusal: a file using a metaprogramming form the
//! parser expands away (annotation/`@derive`, macro, reflection,
//! named argument, default parameter) is NOT formatted, because
//! the AST no longer holds the source form and printing the
//! expansion would emit synthetic `$…` names that do not
//! re-parse and would drop `@deprecated`/`@must_use` enforcement
//! and default-parameter signatures. Callers check
//! `Program::meta_expanded` and report `META_REFUSAL` instead of
//! destroying the source. Preserving those forms needs source
//! nodes in the AST, which is future work.
use crate::ast::*;

/// Why formatting was refused for a metaprogramming file; shared
/// by `yevc fmt` and LSP `textDocument/formatting`.
pub const META_REFUSAL: &str = "formatting refused: this file uses a metaprogramming form (annotation/@derive, macro, reflection, named argument, default parameter, contract clause, or actor declaration) that the parser expands away, so the formatter cannot reproduce the source form; the file was left unchanged";

pub fn format_program(prog: &Program) -> String {
    format_program_with_source(prog, "")
}

/// Format, preserving comments found in `source` (the text `prog` was
/// parsed from).
pub fn format_program_with_source(prog: &Program, source: &str) -> String {
    let mut fmt = Formatter {
        comments: extract_comments(source),
        next_comment: 0,
    };
    let mut out = String::new();
    let mut first = true;
    for item in prog.items.iter() {
        // Synthetic class markers are not source code.
        if matches!(item, Item::Const(c) if c.name.starts_with("$class$")) {
            continue;
        }
        if !first {
            out.push('\n');
        }
        first = false;
        fmt.take_comments_before(item_span(item).line, 0, &mut out);
        out.push_str(&fmt.format_item(item));
        out.push('\n');
    }
    // Trailing comments after the last item.
    let mut rest = String::new();
    fmt.take_comments_before(usize::MAX, 0, &mut rest);
    if !rest.is_empty() {
        if !out.is_empty() {
            out.push('\n');
        }
        out.push_str(&rest);
    }
    out
}

fn item_span(item: &Item) -> crate::diag::Span {
    match item {
        Item::Import(_, span) => *span,
        Item::Fn(f) => f.span,
        Item::Struct(s) => s.span,
        Item::Enum(e) => e.span,
        Item::Const(c) => c.span,
        Item::Impl(im) => im.span,
        Item::Trait(t) => t.span,
        Item::TypeAlias(a) => a.span,
        Item::Class(c) => c.span,
    }
}

fn stmt_span(stmt: &Stmt) -> crate::diag::Span {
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

/// Collect `//` and `/* */` comments with their 1-based start line,
/// ignoring comment markers inside string literals.
fn extract_comments(source: &str) -> Vec<(usize, String)> {
    let chars: Vec<char> = source.chars().collect();
    let mut comments = Vec::new();
    let mut i = 0usize;
    let mut line = 1usize;
    while i < chars.len() {
        let c = chars[i];
        if c == '\n' {
            line += 1;
            i += 1;
        } else if c == '"' || (c == 'f' && chars.get(i + 1) == Some(&'"')) {
            // string / interpolated string literal: skip to closing quote
            if c == 'f' {
                i += 1;
            }
            i += 1;
            while i < chars.len() && chars[i] != '"' && chars[i] != '\n' {
                if chars[i] == '\\' {
                    i += 1;
                }
                i += 1;
            }
            i += 1;
        } else if c == '/' && chars.get(i + 1) == Some(&'/') {
            let start_line = line;
            let mut text = String::new();
            while i < chars.len() && chars[i] != '\n' {
                text.push(chars[i]);
                i += 1;
            }
            comments.push((start_line, text.trim_end().to_string()));
        } else if c == '/' && chars.get(i + 1) == Some(&'*') {
            let start_line = line;
            let mut text = String::new();
            while i < chars.len() {
                if chars[i] == '*' && chars.get(i + 1) == Some(&'/') {
                    text.push_str("*/");
                    i += 2;
                    break;
                }
                if chars[i] == '\n' {
                    line += 1;
                }
                text.push(chars[i]);
                i += 1;
            }
            comments.push((start_line, text.trim_end().to_string()));
        } else {
            i += 1;
        }
    }
    comments
}

struct Formatter {
    comments: Vec<(usize, String)>,
    next_comment: usize,
}

impl Formatter {
    /// Append pending comments that start before `line`, indented.
    fn take_comments_before(&mut self, line: usize, indent: usize, out: &mut String) {
        while self.next_comment < self.comments.len() && self.comments[self.next_comment].0 < line {
            let text = self.comments[self.next_comment].1.clone();
            self.next_comment += 1;
            let pad = "    ".repeat(indent);
            for (i, part) in text.lines().enumerate() {
                if i == 0 {
                    out.push_str(&pad);
                    out.push_str(part.trim_end());
                } else {
                    out.push('\n');
                    out.push_str(&pad);
                    out.push_str(part.trim());
                }
            }
            out.push('\n');
        }
    }
}

pub(crate) fn ty(t: &TypeExpr) -> String {
    match t {
        TypeExpr::Named(n, _) => n.clone(),
        TypeExpr::Option(inner, _) => format!("Option<{}>", ty(inner)),
        TypeExpr::Result(a, b, _) => format!("Result<{}, {}>", ty(a), ty(b)),
        TypeExpr::List(inner, _) => format!("List<{}>", ty(inner)),
        TypeExpr::Tuple(ts, _) => {
            if ts.len() == 1 {
                format!("({},)", ty(&ts[0]))
            } else {
                format!("({})", ts.iter().map(ty).collect::<Vec<_>>().join(", "))
            }
        }
        TypeExpr::Generic(n, args, _) if n == "$async_fn" => {
            // `async fn(A) -> R` (parser encoding)
            format!("async {}", ty(&args[0]))
        }
        TypeExpr::Generic(n, args, _) => format!(
            "{}<{}>",
            n,
            args.iter().map(ty).collect::<Vec<_>>().join(", ")
        ),
        TypeExpr::Fn(params, ret, _) => format!(
            "fn({}) -> {}",
            params.iter().map(ty).collect::<Vec<_>>().join(", "),
            ty(ret)
        ),
        TypeExpr::Ref(mutable, inner, _) => {
            format!("&{}{}", if *mutable { "mut " } else { "" }, ty(inner))
        }
    }
}

fn escape(s: &str) -> String {
    let mut out = String::new();
    for c in s.chars() {
        match c {
            '\\' => out.push_str("\\\\"),
            '"' => out.push_str("\\\""),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            '\0' => out.push_str("\\0"),
            c => out.push(c),
        }
    }
    out
}

fn render_bound(b: crate::ast::RangeBound) -> String {
    match b.suffix {
        Some(sfx) => format!("{}{}", b.value, sfx.text()),
        None => b.value.to_string(),
    }
}

fn pattern(p: &Pattern) -> String {
    match p {
        Pattern::Wildcard => "_".into(),
        Pattern::Binding(n) => n.clone(),
        Pattern::Literal(LitPat::Int(n)) => n.to_string(),
        Pattern::Literal(LitPat::Num(v)) => v.render(),
        Pattern::Literal(LitPat::Bool(b)) => b.to_string(),
        Pattern::Literal(LitPat::Str(s)) => format!("\"{}\"", escape(s)),
        Pattern::Tuple(pats) => {
            if pats.len() == 1 {
                format!("({},)", pattern(&pats[0]))
            } else {
                format!(
                    "({})",
                    pats.iter().map(pattern).collect::<Vec<_>>().join(", ")
                )
            }
        }
        Pattern::Or(alts) => alts.iter().map(pattern).collect::<Vec<_>>().join(" | "),
        Pattern::Variant(head, bindings) => {
            if bindings.is_empty() {
                head.clone()
            } else {
                format!("{head}({})", bindings.join(", "))
            }
        }
        Pattern::Range { lo, hi, inclusive } => format!(
            "{}..{}{}",
            lo.map(render_bound).unwrap_or_default(),
            if *inclusive { "=" } else { "" },
            hi.map(render_bound).unwrap_or_default()
        ),
        Pattern::At(name, inner) => format!("{name} @ {}", pattern(inner)),
        Pattern::Struct { name, fields, rest } => {
            let mut parts: Vec<String> = fields
                .iter()
                .map(|(field, sub)| match sub {
                    Pattern::Binding(bound) if bound == field => field.clone(),
                    _ => format!("{field}: {}", pattern(sub)),
                })
                .collect();
            if *rest {
                parts.push("..".to_string());
            }
            if parts.is_empty() {
                format!("{name} {{}}")
            } else {
                format!("{name} {{ {} }}", parts.join(", "))
            }
        }
    }
}

fn prec(op: BinOp) -> u8 {
    match op {
        BinOp::Or => 1,
        BinOp::And => 2,
        BinOp::BitOr => 3,
        BinOp::BitXor => 4,
        BinOp::BitAnd => 5,
        BinOp::Eq | BinOp::NotEq | BinOp::Lt | BinOp::Le | BinOp::Gt | BinOp::Ge => 6,
        BinOp::Shl | BinOp::Shr => 7,
        BinOp::Add | BinOp::Sub => 8,
        BinOp::Mul | BinOp::Div | BinOp::Mod => 9,
    }
}

fn op_str(op: BinOp) -> &'static str {
    match op {
        BinOp::Add => "+",
        BinOp::Sub => "-",
        BinOp::Mul => "*",
        BinOp::Div => "/",
        BinOp::Mod => "%",
        BinOp::Eq => "==",
        BinOp::NotEq => "!=",
        BinOp::Lt => "<",
        BinOp::Le => "<=",
        BinOp::Gt => ">",
        BinOp::Ge => ">=",
        BinOp::And => "&&",
        BinOp::Or => "||",
        BinOp::BitAnd => "&",
        BinOp::BitOr => "|",
        BinOp::BitXor => "^",
        BinOp::Shl => "<<",
        BinOp::Shr => ">>",
    }
}

impl Formatter {
    fn format_item(&mut self, item: &Item) -> String {
        match item {
            Item::Import(path, _) => format!("import \"{}\";", escape(path)),
            Item::Const(c) => format!(
                "const {}: {} = {};",
                c.name,
                ty(&c.ty),
                self.expr(&c.value, 0)
            ),
            Item::Struct(s) => {
                let tp = if s.type_params.is_empty() {
                    String::new()
                } else {
                    format!("<{}>", s.type_params.join(", "))
                };
                let mut out = format!("struct {}{} {{\n", s.name, tp);
                for (name, t, span) in &s.fields {
                    self.take_comments_before(span.line, 1, &mut out);
                    out.push_str(&format!("    {name}: {},\n", ty(t)));
                }
                out.push('}');
                out
            }
            Item::Enum(e) => {
                let tp = if e.type_params.is_empty() {
                    String::new()
                } else {
                    format!("<{}>", e.type_params.join(", "))
                };
                let mut out = format!("enum {}{} {{\n", e.name, tp);
                for (name, payload, span) in &e.variants {
                    self.take_comments_before(span.line, 1, &mut out);
                    if payload.is_empty() {
                        out.push_str(&format!("    {name},\n"));
                    } else {
                        out.push_str(&format!(
                            "    {name}({}),\n",
                            payload.iter().map(ty).collect::<Vec<_>>().join(", ")
                        ));
                    }
                }
                out.push('}');
                out
            }
            Item::TypeAlias(a) => format!("type {} = {};", a.name, ty(&a.ty)),
            Item::Trait(t) => {
                let mut out = format!("trait {} {{\n", t.name);
                for m in &t.methods {
                    let params = m
                        .params
                        .iter()
                        .map(|(n, t, _)| format!("{n}: {}", ty(t)))
                        .collect::<Vec<_>>()
                        .join(", ");
                    out.push_str(&format!(
                        "    {}fn {}({}) -> {};\n",
                        if m.is_async { "async " } else { "" },
                        m.name,
                        params,
                        ty(&m.ret)
                    ));
                }
                out.push('}');
                out
            }
            Item::Impl(im) => {
                let mut out = match &im.trait_name {
                    Some(t) => format!("impl {t} for {} {{\n", im.type_name),
                    None => format!("impl {} {{\n", im.type_name),
                };
                for m in &im.methods {
                    self.take_comments_before(m.span.line, 1, &mut out);
                    out.push_str("    ");
                    out.push_str(
                        &self
                            .format_item(&Item::Fn(m.clone()))
                            .replace('\n', "\n    "),
                    );
                    out.push('\n');
                }
                out.push('}');
                out
            }
            Item::Class(c) => {
                let mut out = String::new();
                if c.is_abstract {
                    out.push_str("abstract ");
                }
                if c.is_final {
                    out.push_str("final ");
                }
                if c.is_sealed {
                    out.push_str("sealed ");
                }
                out.push_str(&format!("class {}", c.name));
                if let Some((parent, _)) = &c.parent {
                    out.push_str(&format!(" extends {parent}"));
                }
                if !c.implements.is_empty() {
                    out.push_str(&format!(
                        " implements {}",
                        c.implements
                            .iter()
                            .map(|(n, _)| n.clone())
                            .collect::<Vec<_>>()
                            .join(", ")
                    ));
                }
                out.push_str(" {\n");
                for field in &c.fields {
                    self.take_comments_before(field.span.line, 1, &mut out);
                    out.push_str(&format!(
                        "    {} {}: {}",
                        field.vis.keyword(),
                        field.name,
                        ty(&field.ty)
                    ));
                    if let Some(default) = &field.default {
                        out.push_str(&format!(" = {}", self.expr(default, 0)));
                    }
                    out.push_str(",\n");
                }
                for method in &c.methods {
                    self.take_comments_before(method.decl.span.line, 1, &mut out);
                    let mut prefix = format!("    {} ", method.vis.keyword());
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
                        if method.is_abstract {
                            out.push_str(&format!("{prefix}get {prop} -> {};\n", ty(&decl.ret)));
                        } else {
                            out.push_str(&format!(
                                "{prefix}get {prop} -> {} {}\n",
                                ty(&decl.ret),
                                self.block(&decl.body, 1)
                            ));
                        }
                    } else if let Some(prop) = decl.name.strip_prefix("$set$") {
                        let value_ty = decl
                            .params
                            .get(1)
                            .map(|(_, t, _)| ty(t))
                            .unwrap_or_else(|| "Int".to_string());
                        let value_name = decl
                            .params
                            .get(1)
                            .map(|(n, _, _)| n.clone())
                            .unwrap_or_else(|| "value".to_string());
                        if method.is_abstract {
                            out.push_str(&format!(
                                "{prefix}set {prop}({value_name}: {value_ty});\n"
                            ));
                        } else {
                            out.push_str(&format!(
                                "{prefix}set {prop}({value_name}: {value_ty}) {}\n",
                                self.block(&decl.body, 1)
                            ));
                        }
                    } else if method.is_abstract {
                        let params = decl
                            .params
                            .iter()
                            .map(|(n, t, _)| format!("{n}: {}", ty(t)))
                            .collect::<Vec<_>>()
                            .join(", ");
                        out.push_str(&format!(
                            "{prefix}fn {}({params}) -> {};\n",
                            decl.name,
                            ty(&decl.ret)
                        ));
                    } else {
                        let text = self.format_item(&Item::Fn(decl.clone()));
                        out.push_str(&prefix);
                        out.push_str(&text.replace('\n', "\n    "));
                        out.push('\n');
                    }
                }
                out.push('}');
                out
            }
            Item::Fn(f) => {
                let params = f
                    .params
                    .iter()
                    .map(|(n, t, _)| format!("{n}: {}", ty(t)))
                    .collect::<Vec<_>>()
                    .join(", ");
                let tp = if f.type_params.is_empty() {
                    String::new()
                } else {
                    format!(
                        "<{}>",
                        f.type_params
                            .iter()
                            .map(|(n, b)| match b {
                                Some(bound) => format!("{n}: {bound}"),
                                None => n.clone(),
                            })
                            .collect::<Vec<_>>()
                            .join(", ")
                    )
                };
                format!(
                    "{}fn {}{}({}) -> {} {}",
                    if f.is_async { "async " } else { "" },
                    f.name,
                    tp,
                    params,
                    ty(&f.ret),
                    self.block(&f.body, 0)
                )
            }
        }
    }

    fn block(&mut self, b: &Block, indent: usize) -> String {
        if b.stmts.is_empty() && b.tail.is_none() {
            return "{}".into();
        }
        let pad = "    ".repeat(indent + 1);
        let close_pad = "    ".repeat(indent);
        let mut out = String::from("{\n");
        for stmt in &b.stmts {
            self.take_comments_before(stmt_span(stmt).line, indent + 1, &mut out);
            out.push_str(&pad);
            out.push_str(&self.stmt_str(stmt, indent + 1));
            out.push('\n');
        }
        if let Some(tail) = &b.tail {
            self.take_comments_before(tail.span.line, indent + 1, &mut out);
            out.push_str(&pad);
            out.push_str(&self.expr_indent(tail, indent + 1));
            out.push('\n');
        }
        out.push_str(&close_pad);
        out.push('}');
        out
    }

    fn stmt_str(&mut self, stmt: &Stmt, indent: usize) -> String {
        match stmt {
            Stmt::Let {
                name,
                ty: t,
                value,
                mutable,
                ..
            } => {
                let kw = if *mutable { "var" } else { "let" };
                match t {
                    Some(t) => format!(
                        "{kw} {name}: {} = {};",
                        ty(t),
                        self.expr_indent(value, indent)
                    ),
                    None => format!("{kw} {name} = {};", self.expr_indent(value, indent)),
                }
            }
            Stmt::Assign {
                place: target,
                value,
                compound,
                ..
            } => {
                let op = match compound {
                    Some(op) => format!("{}=", op_str(*op)),
                    None => "=".to_string(),
                };
                format!(
                    "{} {} {};",
                    self.expr(target, 0),
                    op,
                    self.expr_indent(value, indent)
                )
            }
            Stmt::Expr(e) => match &e.kind {
                ExprKind::Defer(_) | ExprKind::Select(_) | ExprKind::Guard { .. } => {
                    self.expr_indent(e, indent)
                }
                _ => format!("{};", self.expr_indent(e, indent)),
            },
            Stmt::Return(Some(e), _) => format!("return {};", self.expr_indent(e, indent)),
            Stmt::Return(None, _) => "return;".into(),
            Stmt::Break(label, _) => match label {
                Some(label) => format!("break {label};"),
                None => "break;".into(),
            },
            Stmt::Continue(label, _) => match label {
                Some(label) => format!("continue {label};"),
                None => "continue;".into(),
            },
            Stmt::While {
                cond, body, label, ..
            } => {
                let prefix = match label {
                    Some(label) => format!("{label}: "),
                    None => String::new(),
                };
                format!(
                    "{prefix}while {} {}",
                    self.expr(cond, 0),
                    self.block(body, indent)
                )
            }
            Stmt::For {
                name: var,
                from: start,
                to: end,
                inclusive,
                body,
                label,
                ..
            } => {
                let prefix = match label {
                    Some(label) => format!("{label}: "),
                    None => String::new(),
                };
                format!(
                    "{prefix}for {var} in {}{}{} {}",
                    self.expr(start, 0),
                    if *inclusive { "..=" } else { ".." },
                    self.expr(end, 0),
                    self.block(body, indent)
                )
            }
            Stmt::ForEach {
                name,
                iter,
                body,
                label,
                ..
            } => {
                let prefix = match label {
                    Some(label) => format!("{label}: "),
                    None => String::new(),
                };
                format!(
                    "{prefix}for {name} in {} {}",
                    self.expr(iter, 0),
                    self.block(body, indent)
                )
            }
            Stmt::LetTuple {
                names,
                mutable,
                value,
                ..
            } => format!(
                "{} ({}{}) = {};",
                if *mutable { "var" } else { "let" },
                names.join(", "),
                if names.len() == 1 { "," } else { "" },
                self.expr_indent(value, indent)
            ),
            Stmt::If {
                cond, then, els, ..
            } => {
                let mut s = format!("if {} {}", self.expr(cond, 0), self.block(then, indent));
                if let Some(b) = els {
                    match &**b {
                        StmtOrBlock::Block(b) => {
                            s.push_str(&format!(" else {}", self.block(b, indent)))
                        }
                        StmtOrBlock::If(inner) => {
                            s.push_str(&format!(" else {}", self.stmt_str(inner, indent)))
                        }
                    }
                }
                s
            }
        }
    }

    fn expr_indent(&mut self, e: &Expr, indent: usize) -> String {
        match &e.kind {
            ExprKind::Block(b) => self.block(b, indent),
            ExprKind::Defer(b) => format!("defer {}", self.block(b, indent)),
            ExprKind::Guard { cond, els } => format!(
                "guard {} else {}",
                self.expr(cond, 0),
                self.block(els, indent)
            ),
            ExprKind::Select(arms) => {
                let pad = "    ".repeat(indent + 1);
                let close = "    ".repeat(indent);
                let mut s = String::from("select {\n");
                for arm in arms {
                    self.take_comments_before(arm.span.line, indent + 1, &mut s);
                    s.push_str(&pad);
                    match &arm.kind {
                        SelectArmKind::Recv { binding, channel } => {
                            match binding {
                                Some(name) => s.push_str(&format!("{name} = ")),
                                None => s.push_str("_ = "),
                            }
                            s.push_str(&format!("{}.recv()", self.expr(channel, 9)));
                        }
                        SelectArmKind::Timeout(ms) => {
                            s.push_str(&format!("timeout({})", self.expr(ms, 0)))
                        }
                        SelectArmKind::Default => s.push_str("default"),
                    }
                    s.push_str(" => ");
                    s.push_str(&self.block(&arm.body, indent + 1));
                    s.push_str(",\n");
                }
                s.push_str(&close);
                s.push('}');
                s
            }
            ExprKind::If(cond, then, els) => {
                format!(
                    "if {} {} else {}",
                    self.expr(cond, 0),
                    self.block(then, indent),
                    self.block(els, indent)
                )
            }
            ExprKind::Match(scrut, arms) => {
                let pad = "    ".repeat(indent + 1);
                let close = "    ".repeat(indent);
                let mut s = format!("match {} {{\n", self.expr(scrut, 0));
                for arm in arms {
                    self.take_comments_before(arm.span.line, indent + 1, &mut s);
                    s.push_str(&pad);
                    s.push_str(&pattern(&arm.pattern));
                    if let Some(guard) = &arm.guard {
                        s.push_str(&format!(" if {}", self.expr(guard, 0)));
                    }
                    s.push_str(" => ");
                    match &arm.body {
                        ArmBody::Expr(e) => s.push_str(&self.expr_indent(e, indent + 1)),
                        ArmBody::Block(b) => s.push_str(&self.block(b, indent + 1)),
                    }
                    s.push_str(",\n");
                }
                s.push_str(&close);
                s.push('}');
                s
            }
            _ => self.expr(e, 0),
        }
    }

    fn expr(&mut self, e: &Expr, parent_prec: u8) -> String {
        match &e.kind {
            ExprKind::Int(n) => n.to_string(),
            ExprKind::Num(v) => {
                let s = v.render();
                // A negative literal in postfix position needs
                // parentheses: `(-128i8).checked_neg()`.
                if parent_prec >= 9 && s.starts_with('-') {
                    format!("({s})")
                } else {
                    s
                }
            }
            ExprKind::Float(n) => {
                let s = format!("{n}");
                if s.contains('.') || s.contains('e') {
                    s
                } else {
                    format!("{s}.0")
                }
            }
            ExprKind::Bool(b) => b.to_string(),
            ExprKind::Str(s) => format!("\"{}\"", escape(s)),
            ExprKind::Name(n) => n.clone(),
            ExprKind::TupleLit(items) => {
                if items.len() == 1 {
                    format!("({},)", self.expr(&items[0], 0))
                } else {
                    format!(
                        "({})",
                        items
                            .iter()
                            .map(|i| self.expr(i, 0))
                            .collect::<Vec<_>>()
                            .join(", ")
                    )
                }
            }
            ExprKind::Try(inner) => format!("{}?", self.expr(inner, 9)),
            ExprKind::Yield(inner) => format!("yield {}", self.expr(inner, 0)),
            ExprKind::Await(inner) => format!("await {}", self.expr(inner, 9)),
            ExprKind::Lambda { params, ret, body }
            | ExprKind::AsyncLambda { params, ret, body } => {
                let async_prefix = if matches!(e.kind, ExprKind::AsyncLambda { .. }) {
                    "async "
                } else {
                    ""
                };
                let ps = params
                    .iter()
                    .map(|(n, t, _)| match t {
                        Some(t) => format!("{n}: {}", ty(t)),
                        None => n.clone(),
                    })
                    .collect::<Vec<_>>()
                    .join(", ");
                let r = match ret {
                    Some(t) => format!(" -> {}", ty(t)),
                    None => String::new(),
                };
                match &body.kind {
                    ExprKind::Block(b) => {
                        format!("{async_prefix}|{ps}|{r} {}", self.block(b, 0))
                    }
                    _ => format!("{async_prefix}|{ps}|{r} {}", self.expr(body, 0)),
                }
            }
            ExprKind::GenericCall(name, type_args, args) => format!(
                "{name}::<{}>({})",
                type_args.iter().map(ty).collect::<Vec<_>>().join(", "),
                args.iter()
                    .map(|a| self.expr(a, 0))
                    .collect::<Vec<_>>()
                    .join(", ")
            ),
            ExprKind::ListLit(items) => format!(
                "[{}]",
                items
                    .iter()
                    .map(|i| self.expr(i, 0))
                    .collect::<Vec<_>>()
                    .join(", ")
            ),
            ExprKind::Qualified(parts) => parts.join("::"),
            ExprKind::StructLit(name, fields) => format!(
                "{name} {{ {} }}",
                fields
                    .iter()
                    .map(|(n, v, _)| format!("{n}: {}", self.expr(v, 0)))
                    .collect::<Vec<_>>()
                    .join(", ")
            ),
            ExprKind::Call(callee, args) => format!(
                "{}({})",
                self.expr(callee, 9),
                args.iter()
                    .map(|a| self.expr(a, 0))
                    .collect::<Vec<_>>()
                    .join(", ")
            ),
            ExprKind::Field(recv, name) => format!("{}.{name}", self.expr(recv, 9)),
            ExprKind::Index(recv, index) => {
                format!("{}[{}]", self.expr(recv, 9), self.expr(index, 0))
            }
            ExprKind::Unary(op, inner) => {
                let prefix = match op {
                    UnOp::Neg => "-",
                    UnOp::Not => "!",
                    UnOp::Ref => "&",
                    UnOp::RefMut => "&mut ",
                    UnOp::BitNot => "~",
                };
                let s = format!("{prefix}{}", self.expr(inner, 9));
                if parent_prec >= 9 {
                    format!("({s})")
                } else {
                    s
                }
            }
            ExprKind::Binary(op, lhs, rhs) => {
                let op = *op;
                let p = prec(op);
                let s = format!(
                    "{} {} {}",
                    self.expr(lhs, p),
                    op_str(op),
                    self.expr(rhs, p + 1)
                );
                if p < parent_prec {
                    format!("({s})")
                } else {
                    s
                }
            }
            ExprKind::Block(b) => self.block(b, 0),
            ExprKind::If(..)
            | ExprKind::Match(..)
            | ExprKind::Defer(_)
            | ExprKind::Select(_)
            | ExprKind::Guard { .. } => self.expr_indent(e, 0),
        }
    }
}
