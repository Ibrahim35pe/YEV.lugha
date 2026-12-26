//! yev fmt: canonical formatting from the AST.
//!
//! The input program must come from a source-preserving parse
//! (`Parser::for_formatting`): metaprogramming forms
//! (annotations/`@derive`, macros, reflection, named/default
//! arguments, contract clauses, loop/class invariants, actor
//! declarations), generators, plain classes and `impl`
//! modifiers are recorded as written instead of expanded, so
//! every file formats — there is no refusal. Closure10
//! stage 9 also preserves `if let`/`while let`/pattern
//! `let ... else` chains, interpolated strings and the
//! `interface` keyword as written. See
//! `docs/deepen9-fmt.md` for the declared criteria.
//!
//! Comments keep their text and attachment: standalone
//! comments stay before the following construct, trailing
//! same-line comments stay trailing, end-of-block comments
//! stay inside the block, and a blank line separating
//! statements or a comment group is preserved (collapsed to
//! one). A comment inside an expression or argument/parameter
//! list stays inside it (closure12 stage 9): a block comment
//! prints inline before the sub-expression or parameter that
//! followed it, and a line comment prints there too, with the
//! rest of the expression continuing on the next line at one
//! extra indent level. Formatting is
//! idempotent: `fmt(fmt(x)) == fmt(x)` byte for byte, proven
//! over the corpus by `scripts/check_deepen9_fmt.py`.
use crate::ast::*;
use crate::diag::Span;

pub fn format_program(prog: &Program) -> String {
    format_program_with_source(prog, "")
}

/// Format, preserving comments found in `source` (the text
/// `prog` was parsed from).
pub fn format_program_with_source(prog: &Program, source: &str) -> String {
    let mut fmt = Formatter {
        comments: extract_comments(source),
        next_comment: 0,
    };
    let mut out = String::new();
    let mut first = true;
    for (index, item) in prog.items.iter().enumerate() {
        // Synthetic constants are not source code. A preserving
        // parse does not produce them; this guards callers that
        // hand over a normal parse.
        if matches!(item, Item::Const(c) if c.name.starts_with('$')) {
            continue;
        }
        if !first {
            out.push('\n');
        }
        first = false;
        let start = item_start(item);
        let last_comment = fmt.take_leading(start, 0, &mut out, None);
        if let Some(end_line) = last_comment {
            if start.0 > end_line + 1 {
                out.push('\n');
            }
        }
        let mut text = fmt.format_item(item, 0);
        // Trailing comments still pending inside the item's
        // line range (header/signature comments no member
        // claimed, or a comment after the closing brace on
        // the same line) stay with the item.
        let next_start = prog
            .items
            .get(index + 1)
            .map(item_start)
            .unwrap_or((usize::MAX, usize::MAX));
        fmt.take_trailing(
            item_span(item).line,
            item_span(item).end_pos().0,
            next_start,
            0,
            &mut text,
        );
        out.push_str(&text);
        out.push('\n');
    }
    // Comments after the last item (or a comment-only file).
    if fmt.next_comment < fmt.comments.len() {
        if !out.is_empty() {
            out.push('\n');
        }
        fmt.take_leading((usize::MAX, usize::MAX), 0, &mut out, None);
    }
    wrap_long_lines(&out)
}

/// Line wrapping (closure stage 9): a formatted line longer
/// than 100 columns that contains a call/argument or list
/// bracket with top-level commas is broken one argument per
/// line, indented one level, closing bracket on its own line.
/// Applied recursively to still-long argument lines. Lines with
/// trailing comments and lines without a breakable bracket are
/// left alone. Idempotent because the AST printer re-emits the
/// single-line form and this pass re-wraps it identically.
const FMT_MAX_WIDTH: usize = 100;

fn wrap_long_lines(text: &str) -> String {
    let mut out = String::new();
    for line in text.lines() {
        out.push_str(&wrap_one_line(line));
        out.push('\n');
    }
    if !text.ends_with('\n') && out.ends_with('\n') {
        out.pop();
    }
    out
}

fn wrap_one_line(line: &str) -> String {
    if line.chars().count() <= FMT_MAX_WIDTH {
        return line.to_string();
    }
    // Find the first '(' or '[' outside strings/comments whose
    // matching close holds a top-level comma.
    let bytes: Vec<char> = line.chars().collect();
    let mut in_string = false;
    let mut escaped = false;
    let mut i = 0;
    while i < bytes.len() {
        let c = bytes[i];
        if in_string {
            if escaped {
                escaped = false;
            } else if c == '\\' {
                escaped = true;
            } else if c == '"' {
                in_string = false;
            }
            i += 1;
            continue;
        }
        if c == '"' {
            in_string = true;
        } else if c == '/' && i + 1 < bytes.len() && bytes[i + 1] == '/' {
            return line.to_string();
        } else if c == '(' || c == '[' {
            if let Some(wrapped) = try_wrap_at(line, &bytes, i) {
                return wrapped;
            }
        }
        i += 1;
    }
    line.to_string()
}

fn try_wrap_at(line: &str, bytes: &[char], open: usize) -> Option<String> {
    let open_c = bytes[open];
    let close_c = if open_c == '(' { ')' } else { ']' };
    let mut depth = 0i32;
    let mut angle = 0i32;
    let mut in_string = false;
    let mut escaped = false;
    let mut commas: Vec<usize> = Vec::new();
    let mut close: Option<usize> = None;
    let mut i = open;
    while i < bytes.len() {
        let c = bytes[i];
        if in_string {
            if escaped {
                escaped = false;
            } else if c == '\\' {
                escaped = true;
            } else if c == '"' {
                in_string = false;
            }
            i += 1;
            continue;
        }
        match c {
            '"' => in_string = true,
            '/' if i + 1 < bytes.len() && bytes[i + 1] == '/' => return None,
            '<' if i > 0
                && (bytes[i - 1].is_alphanumeric()
                    || bytes[i - 1] == '_'
                    || bytes[i - 1] == '>') =>
            {
                angle += 1;
            }
            '>' if angle > 0 => angle -= 1,
            '(' | '[' | '{' => depth += 1,
            ')' | ']' | '}' => {
                depth -= 1;
                if depth == 0 {
                    if c != close_c {
                        return None;
                    }
                    close = Some(i);
                    break;
                }
            }
            ',' if depth == 1 && angle == 0 => commas.push(i),
            _ => {}
        }
        i += 1;
    }
    let close = close?;
    if commas.is_empty() {
        return None;
    }
    let indent_len = line.len() - line.trim_start().len();
    let indent = &line[..indent_len];
    let arg_indent = format!("{indent}    ");
    let char_to_byte = |idx: usize| -> usize {
        line.char_indices()
            .nth(idx)
            .map(|(b, _)| b)
            .unwrap_or(line.len())
    };
    let mut parts: Vec<String> = Vec::new();
    let mut start = open + 1;
    for comma in &commas {
        parts.push(
            line[char_to_byte(start)..char_to_byte(*comma)]
                .trim()
                .to_string(),
        );
        start = comma + 1;
    }
    parts.push(
        line[char_to_byte(start)..char_to_byte(close)]
            .trim()
            .to_string(),
    );
    if parts.iter().any(|p| p.is_empty()) {
        return None;
    }
    let head = &line[..char_to_byte(open + 1)];
    let tail = &line[char_to_byte(close)..];
    let mut out = String::new();
    out.push_str(head);
    out.push('\n');
    for (idx, part) in parts.iter().enumerate() {
        out.push_str(&arg_indent);
        let arg_line = format!("{arg_indent}{part}");
        let wrapped = wrap_one_line(&arg_line);
        out.push_str(wrapped.trim_start());
        if idx + 1 < parts.len() {
            out.push(',');
        }
        out.push('\n');
    }
    out.push_str(indent);
    out.push_str(tail);
    Some(out)
}

/// Effective start of an expression: operator/postfix spans
/// sit on the operator token, so the leftmost sub-expression
/// decides where the expression begins. Inline-comment
/// attachment keys off this, so `1 /* c */ + 2` keeps the
/// comment inside the sum (before `2`) instead of pulling it
/// before `1`.
fn expr_start(e: &Expr) -> (usize, usize) {
    match &e.kind {
        ExprKind::Binary(_, lhs, _)
        | ExprKind::Coalesce(lhs, _)
        | ExprKind::Call(lhs, _)
        | ExprKind::Field(lhs, _)
        | ExprKind::Index(lhs, _)
        | ExprKind::Try(lhs)
        | ExprKind::SafeNav(lhs, _, _) => expr_start(lhs),
        _ => (e.span.line, e.span.col),
    }
}

fn item_span(item: &Item) -> Span {
    match item {
        Item::Import(_, span, _, _) => *span,
        Item::Fn(f) => f.span,
        Item::Struct(s) => s.span,
        Item::Enum(e) => e.span,
        Item::Const(c) => c.span,
        Item::Impl(im) => im.span,
        Item::Trait(t) => t.span,
        Item::TypeAlias(a) => a.span,
        Item::Class(c) => c.span,
        Item::Macro(m) => m.span,
        Item::Actor(a) => a.span,
    }
}

/// Start position including leading annotations.
fn item_start(item: &Item) -> (usize, usize) {
    let anns: &[Annotation] = match item {
        Item::Fn(f) => &f.annotations,
        Item::Struct(s) => &s.annotations,
        Item::Enum(e) => &e.annotations,
        Item::Const(c) => &c.annotations,
        Item::Class(c) => &c.annotations,
        _ => &[],
    };
    start_with_annotations(anns, item_span(item))
}

fn start_with_annotations(anns: &[Annotation], span: Span) -> (usize, usize) {
    match anns.first() {
        Some(ann) => (ann.span.line, ann.span.col),
        None => (span.line, span.col),
    }
}

/// Last source line of a statement, including its blocks.
/// Some statement spans end before their `else` block (a
/// pattern `let ... else` span ends at the value), which made
/// the blank-line logic invent a blank line after it on the
/// second format (closure12 stage 9).
fn stmt_end_line(stmt: &Stmt) -> usize {
    fn block_end(b: &Block) -> usize {
        b.span.end_pos().0
    }
    fn else_end(els: &Option<Box<StmtOrBlock>>) -> usize {
        match els {
            Some(boxed) => match &**boxed {
                StmtOrBlock::Block(b) => block_end(b),
                StmtOrBlock::If(inner) => stmt_end_line(inner),
            },
            None => 0,
        }
    }
    let own = stmt_span(stmt).end_pos().0;
    let nested = match stmt {
        Stmt::LocalFn(decl) => block_end(&decl.body),
        Stmt::GuardLet { els, .. } => block_end(els),
        Stmt::LetPattern { els, .. } => els.as_ref().map(block_end).unwrap_or(0),
        Stmt::If { then, els, .. } | Stmt::IfLet { then, els, .. } => {
            block_end(then).max(else_end(els))
        }
        Stmt::While { body, .. }
        | Stmt::WhileLet { body, .. }
        | Stmt::For { body, .. }
        | Stmt::ForEach { body, .. } => block_end(body),
        _ => 0,
    };
    own.max(nested)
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
        | Stmt::LetTuple { span, .. }
        | Stmt::IfLet { span, .. }
        | Stmt::WhileLet { span, .. }
        | Stmt::LetPattern { span, .. }
        | Stmt::GuardLet { span, .. } => *span,
        Stmt::LocalFn(decl) => decl.span,
        Stmt::Expr(e) => e.span,
    }
}

#[derive(Clone, Debug)]
struct Comment {
    line: usize,
    col: usize,
    end_line: usize,
    text: String,
    /// Code precedes the comment on its start line, so it
    /// trails that code rather than leading the next
    /// construct.
    trailing: bool,
}

/// Collect `//` (including `///` doc) and `/* */` comments,
/// ignoring comment markers inside string and character
/// literals and in the text of an interpolated string. A
/// comment inside an interpolation hole (`f"{/* c */ x}"`) is
/// code, not string text, and is collected (closure12
/// stage 9: it used to be dropped by formatting).
fn extract_comments(source: &str) -> Vec<Comment> {
    let mut scanner = CommentScanner {
        chars: source.chars().collect(),
        i: 0,
        line: 1,
        line_start: 0,
        code_on_line: false,
        comments: Vec::new(),
    };
    scanner.scan_code(false);
    scanner.comments
}

struct CommentScanner {
    chars: Vec<char>,
    i: usize,
    line: usize,
    line_start: usize, // char index of line start
    code_on_line: bool,
    comments: Vec<Comment>,
}

impl CommentScanner {
    fn peek(&self, ahead: usize) -> Option<char> {
        self.chars.get(self.i + ahead).copied()
    }

    /// Scan code until EOF, or (when `in_hole`) until the `}`
    /// closing the interpolation hole at brace depth zero,
    /// which is consumed.
    fn scan_code(&mut self, in_hole: bool) {
        let mut brace_depth = 0usize;
        while self.i < self.chars.len() {
            let c = self.chars[self.i];
            if c == '\n' {
                self.line += 1;
                self.i += 1;
                self.line_start = self.i;
                self.code_on_line = false;
            } else if in_hole && c == '}' && brace_depth == 0 {
                self.i += 1;
                self.code_on_line = true;
                return;
            } else if c == '"' || (c == 'f' && self.peek(1) == Some('"')) {
                self.scan_string(c == 'f');
            } else if c == '\''
                && (self.peek(2) == Some('\'')
                    || (self.peek(1) == Some('\\') && self.peek(3) == Some('\'')))
            {
                // Character literal: `'/'`, `'\''`, …
                self.code_on_line = true;
                self.i += if self.peek(1) == Some('\\') { 4 } else { 3 };
            } else if c == '/' && self.peek(1) == Some('/') {
                let start_line = self.line;
                let col = self.i - self.line_start + 1;
                let trailing = self.code_on_line;
                let mut text = String::new();
                while self.i < self.chars.len() && self.chars[self.i] != '\n' {
                    text.push(self.chars[self.i]);
                    self.i += 1;
                }
                self.comments.push(Comment {
                    line: start_line,
                    col,
                    end_line: start_line,
                    text: text.trim_end().to_string(),
                    trailing,
                });
            } else if c == '/' && self.peek(1) == Some('*') {
                let start_line = self.line;
                let col = self.i - self.line_start + 1;
                let trailing = self.code_on_line;
                let mut text = String::new();
                while self.i < self.chars.len() {
                    if self.chars[self.i] == '*' && self.peek(1) == Some('/') {
                        text.push_str("*/");
                        self.i += 2;
                        break;
                    }
                    if self.chars[self.i] == '\n' {
                        self.line += 1;
                        text.push(self.chars[self.i]);
                        self.i += 1;
                        self.line_start = self.i;
                        continue;
                    }
                    text.push(self.chars[self.i]);
                    self.i += 1;
                }
                // Code before a following comment on the closing
                // line is whatever preceded this comment.
                self.comments.push(Comment {
                    line: start_line,
                    col,
                    end_line: self.line,
                    text: text.trim_end().to_string(),
                    trailing,
                });
            } else {
                if in_hole {
                    match c {
                        '{' => brace_depth += 1,
                        '}' => brace_depth = brace_depth.saturating_sub(1),
                        _ => {}
                    }
                }
                if !c.is_whitespace() {
                    self.code_on_line = true;
                }
                self.i += 1;
            }
        }
    }

    /// Scan a string literal starting at the opening quote
    /// (or the `f` before it). Interpolated holes are scanned
    /// as code so their comments are collected; `{{` and
    /// `}}` are literal braces in the text.
    fn scan_string(&mut self, interpolated: bool) {
        self.code_on_line = true;
        if interpolated {
            self.i += 1; // the `f`
        }
        self.i += 1; // opening quote
        while self.i < self.chars.len() {
            let c = self.chars[self.i];
            if c == '\n' {
                // Unterminated on this line (the parser reports
                // it); stop so later lines still scan as code.
                // An interpolated string may legitimately span
                // lines inside a hole, which scan_code handles.
                return;
            }
            if c == '\\' {
                self.i += 2;
                continue;
            }
            if c == '"' {
                self.i += 1;
                return;
            }
            if interpolated && c == '{' {
                if self.peek(1) == Some('{') {
                    self.i += 2;
                    continue;
                }
                self.i += 1; // opening brace of the hole
                self.scan_code(true);
                continue;
            }
            if interpolated && c == '}' && self.peek(1) == Some('}') {
                self.i += 2;
                continue;
            }
            self.i += 1;
        }
    }
}

struct Formatter {
    comments: Vec<Comment>,
    next_comment: usize,
}

impl Formatter {
    fn peek_comment(&self) -> Option<&Comment> {
        self.comments.get(self.next_comment)
    }

    /// Emit pending comments starting before `pos`, at
    /// `indent`, each on its own line. A blank line before a
    /// comment group (relative to `prev_end_line`, the end
    /// line of the previous construct, or between comment
    /// groups) is preserved, collapsed to one. Returns the
    /// end line of the last comment emitted.
    fn take_leading(
        &mut self,
        pos: (usize, usize),
        indent: usize,
        out: &mut String,
        prev_end_line: Option<usize>,
    ) -> Option<usize> {
        let mut last_end: Option<usize> = None;
        let mut prev = prev_end_line;
        while let Some(comment) = self.peek_comment() {
            if (comment.line, comment.col) >= pos {
                break;
            }
            let comment = comment.clone();
            self.next_comment += 1;
            if let Some(prev_line) = prev {
                if comment.line > prev_line + 1 {
                    out.push('\n');
                }
            }
            let pad = "    ".repeat(indent);
            out.push_str(&pad);
            out.push_str(&render_comment(&comment.text, &pad));
            out.push('\n');
            prev = Some(comment.end_line);
            last_end = Some(comment.end_line);
        }
        last_end
    }

    /// Append pending trailing comments whose start line is
    /// in `start_line..=end_line` and which start before
    /// `before` (the next construct, so a same-line
    /// intra-expression comment of the next statement is not
    /// stolen as this one's trailing comment; closure12
    /// stage 9) to the end of `text` (the construct they
    /// trail or sit inside). Standalone
    /// comments in the range are left for the next leading
    /// step; queue order is source order, so a standalone
    /// comment blocks later trailing ones from being taken
    /// here — they surface as leading comments instead.
    fn take_trailing(
        &mut self,
        start_line: usize,
        end_line: usize,
        before: (usize, usize),
        indent: usize,
        text: &mut String,
    ) {
        let mut taken: Vec<Comment> = Vec::new();
        while let Some(comment) = self.peek_comment() {
            if !comment.trailing
                || comment.line < start_line
                || comment.line > end_line
                || (comment.line, comment.col) >= before
            {
                break;
            }
            taken.push(comment.clone());
            self.next_comment += 1;
        }
        append_trailing(text, &taken, indent);
    }

    /// Consume pending comments starting before `pos` and
    /// render them inline, for a comment that sat inside an
    /// expression, argument list, parameter list or header
    /// (closure12 stage 9). The caller is about to print the
    /// sub-expression or parameter at `pos`; every construct
    /// starting earlier has already claimed its leading
    /// comments, so what is still pending here belongs to
    /// this construct's interior. A block comment prints
    /// inline (`/* c */ expr`); a line comment prints inline
    /// and the expression continues on the next line, one
    /// indent level deeper, so the comment cannot swallow
    /// code. The result is empty, or ends with the separator
    /// (a space, or newline + pad) before the construct.
    fn take_inline_before(&mut self, pos: (usize, usize), indent: usize) -> String {
        let mut out = String::new();
        while let Some(comment) = self.peek_comment() {
            if (comment.line, comment.col) >= pos {
                break;
            }
            let comment = comment.clone();
            self.next_comment += 1;
            if comment.text.starts_with("//") {
                out.push_str(&comment.text);
                out.push('\n');
                out.push_str(&"    ".repeat(indent + 1));
            } else {
                let pad = "    ".repeat(indent + 1);
                out.push_str(&render_comment(&comment.text, &pad));
                out.push(' ');
            }
        }
        out
    }

    /// Blank-line separation before a construct: one blank
    /// line when the source had one between the previous
    /// construct (or its leading comments) and this one.
    fn blank_before(
        out: &mut String,
        prev_end_line: Option<usize>,
        last_comment_end: Option<usize>,
        start_line: usize,
    ) {
        if let Some(prev) = last_comment_end.or(prev_end_line) {
            if start_line > prev + 1 {
                out.push('\n');
            }
        }
    }
}

/// Append trailing comments to a line, block comments first
/// so a line comment cannot swallow a following comment's
/// text. When several line comments trail one construct
/// (e.g. one per element of a multi-line list literal), the
/// first stays trailing and the rest become a standalone
/// group after a blank line — the position a re-parse
/// assigns them as leading comments of the next construct,
/// so the result is idempotent.
fn append_trailing(text: &mut String, comments: &[Comment], indent: usize) {
    for comment in comments.iter().filter(|c| !c.text.starts_with("//")) {
        text.push(' ');
        text.push_str(&render_comment(&comment.text, ""));
    }
    let mut line_comments = comments.iter().filter(|c| c.text.starts_with("//"));
    if let Some(first) = line_comments.next() {
        text.push(' ');
        text.push_str(&render_comment(&first.text, ""));
    }
    let rest: Vec<&Comment> = line_comments.collect();
    if !rest.is_empty() {
        let pad = "    ".repeat(indent);
        text.push_str("\n\n");
        for (i, comment) in rest.iter().enumerate() {
            if i > 0 {
                text.push('\n');
            }
            text.push_str(&pad);
            text.push_str(&render_comment(&comment.text, &pad));
        }
    }
}

/// Render a comment at `pad`: first line as written (the
/// caller supplies the pad), interior lines of a block
/// comment dedented by their common indent and reindented
/// to `pad`, preserving relative indentation.
fn render_comment(text: &str, pad: &str) -> String {
    let mut lines = text.lines();
    let first = lines.next().unwrap_or("");
    let rest: Vec<&str> = lines.collect();
    if rest.is_empty() {
        return first.trim_end().to_string();
    }
    let common = rest
        .iter()
        .filter(|l| !l.trim().is_empty())
        .map(|l| l.len() - l.trim_start().len())
        .min()
        .unwrap_or(0);
    let mut out = first.trim_end().to_string();
    for line in rest {
        out.push('\n');
        if line.trim().is_empty() {
            continue;
        }
        out.push_str(pad);
        out.push_str(line[common.min(line.len())..].trim_end());
    }
    out
}

fn ty_span(t: &TypeExpr) -> Span {
    match t {
        TypeExpr::Named(_, span)
        | TypeExpr::Option(_, span)
        | TypeExpr::Result(_, _, span)
        | TypeExpr::List(_, span)
        | TypeExpr::Tuple(_, span)
        | TypeExpr::Generic(_, _, span)
        | TypeExpr::Fn(_, _, span)
        | TypeExpr::Ref(_, _, span) => *span,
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
        TypeExpr::Generic(n, args, _) if n == "$dyn" => {
            format!("dyn {}", trait_use_display(&ty(&args[0])))
        }
        TypeExpr::Generic(n, args, _) if n == "Array" && args.len() == 2 => {
            let len = ty(&args[1]);
            format!(
                "Array<{}, {}>",
                ty(&args[0]),
                len.strip_prefix("$const").unwrap_or(&len)
            )
        }
        TypeExpr::Generic(n, args, _) if n == "$assoc" => {
            format!("{}::{}", ty(&args[0]), ty(&args[1]))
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
            c if (c as u32) < 0x20 || (c as u32) == 0x7f => {
                out.push_str(&format!("\\u{{{:x}}}", c as u32));
            }
            c => out.push(c),
        }
    }
    out
}

fn annotation_text(ann: &Annotation) -> String {
    if ann.args.is_empty() {
        format!("@{}", ann.name)
    } else {
        let args = ann
            .args
            .iter()
            .map(|arg| match arg {
                AnnArg::Ident(name, _) => name.clone(),
                AnnArg::Str(s, _) => format!("\"{}\"", escape(s)),
            })
            .collect::<Vec<_>>()
            .join(", ");
        format!("@{}({args})", ann.name)
    }
}

fn render_bound(b: crate::ast::RangeBound) -> String {
    if b.is_char {
        let c = char::from_u32(b.value as u32).expect("Char bound is a scalar value");
        return crate::ast::render_char_literal(c);
    }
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
    /// Annotation lines at `indent`, each on its own line,
    /// without a trailing newline on the last.
    fn annotations(&mut self, anns: &[Annotation], indent: usize, out: &mut String) {
        let pad = "    ".repeat(indent);
        for ann in anns {
            out.push_str(&pad);
            out.push_str(&annotation_text(ann));
            out.push('\n');
        }
    }

    fn format_item(&mut self, item: &Item, indent: usize) -> String {
        let pad = "    ".repeat(indent);
        match item {
            Item::Import(path, _, kind, cfg) => {
                let mut out = match kind {
                    ImportKind::Reexport => format!("pub import \"{}\"", escape(path)),
                    ImportKind::All => format!("import \"{}\"", escape(path)),
                    ImportKind::Alias(a) => format!("import \"{}\" as {a}", escape(path)),
                    ImportKind::Names(names) => format!(
                        "import \"{}\" {{{}}}",
                        escape(path),
                        names
                            .iter()
                            .map(|(n, a)| match a {
                                Some(a) => format!("{n} as {a}"),
                                None => n.clone(),
                            })
                            .collect::<Vec<_>>()
                            .join(", ")
                    ),
                };
                if let Some(cfg) = cfg {
                    if let Some(name) = cfg.strip_prefix('!') {
                        out.push_str(&format!(" if !{name}"));
                    } else {
                        out.push_str(&format!(" if {cfg}"));
                    }
                }
                out.push(';');
                out
            }
            Item::Const(c) => {
                let mut out = String::new();
                self.annotations(&c.annotations, indent, &mut out);
                out.push_str(&pad);
                out.push_str(&format!(
                    "const {}: {} = {};",
                    c.name,
                    ty(&c.ty),
                    self.expr_indent(&c.value, indent)
                ));
                out[pad.len()..].to_string()
            }
            Item::TypeAlias(a) => format!("type {} = {};", a.name, ty(&a.ty)),
            Item::Macro(m) => {
                let body = self.expr_indent(&m.body, indent);
                format!("macro {}({}) => {};", m.name, m.params.join(", "), body)
            }
            Item::Struct(s) => {
                let mut out = String::new();
                self.annotations(&s.annotations, indent, &mut out);
                out.push_str(&pad);
                let tp = type_params(&s.type_params);
                let mut members = String::new();
                let mut prev_end = None;
                enum SMember<'a> {
                    Field(&'a (String, TypeExpr, Span)),
                    Special(&'a (bool, String, TypeExpr, Expr, Span)),
                }
                let mut smembers: Vec<(usize, usize, SMember)> = Vec::new();
                for f in &s.fields {
                    smembers.push((f.2.line, f.2.col, SMember::Field(f)));
                }
                for f in &s.special_fields {
                    smembers.push((f.4.line, f.4.col, SMember::Special(f)));
                }
                smembers.sort_by_key(|(line, col, _)| (*line, *col));
                for (_, _, member) in smembers {
                    let (span, mut line) = match member {
                        SMember::Field((name, t, span)) => {
                            (*span, format!("{}    {name}: {},", pad, ty(t)))
                        }
                        SMember::Special((is_lazy, name, t, init, span)) => (
                            *span,
                            format!(
                                "{}    {}{name}: {} = {},",
                                pad,
                                if *is_lazy { "lazy " } else { "static " },
                                ty(t),
                                self.expr(init, 0, indent + 1)
                            ),
                        ),
                    };
                    let last = self.take_leading(
                        (span.line, span.col),
                        indent + 1,
                        &mut members,
                        prev_end,
                    );
                    Self::blank_before(&mut members, prev_end, last, span.line);
                    self.take_trailing(
                        span.line,
                        span.end_pos().0,
                        (usize::MAX, usize::MAX),
                        indent + 1,
                        &mut line,
                    );
                    members.push_str(&line);
                    members.push('\n');
                    prev_end = Some(span.end_pos().0);
                }
                self.take_leading(s.span.end_pos(), indent + 1, &mut members, prev_end);
                if members.is_empty() {
                    out.push_str(&format!("struct {}{tp} {{}}", s.name));
                } else {
                    out.push_str(&format!("struct {}{tp} {{\n{members}{pad}}}", s.name));
                }
                out[pad.len()..].to_string()
            }
            Item::Enum(e) => {
                let mut out = String::new();
                self.annotations(&e.annotations, indent, &mut out);
                out.push_str(&pad);
                let tp = type_params(&e.type_params);
                let mut members = String::new();
                let mut prev_end = None;
                for (name, payload, span) in &e.variants {
                    let last = self.take_leading(
                        (span.line, span.col),
                        indent + 1,
                        &mut members,
                        prev_end,
                    );
                    Self::blank_before(&mut members, prev_end, last, span.line);
                    let mut line = if payload.is_empty() {
                        format!("{pad}    {name},")
                    } else {
                        format!(
                            "{pad}    {name}({}),",
                            payload.iter().map(ty).collect::<Vec<_>>().join(", ")
                        )
                    };
                    self.take_trailing(
                        span.line,
                        span.end_pos().0,
                        (usize::MAX, usize::MAX),
                        indent + 1,
                        &mut line,
                    );
                    members.push_str(&line);
                    members.push('\n');
                    prev_end = Some(span.end_pos().0);
                }
                self.take_leading(e.span.end_pos(), indent + 1, &mut members, prev_end);
                if members.is_empty() {
                    out.push_str(&format!("enum {}{tp} {{}}", e.name));
                } else {
                    out.push_str(&format!("enum {}{tp} {{\n{members}{pad}}}", e.name));
                }
                out[pad.len()..].to_string()
            }
            Item::Trait(t) => {
                let mut members = String::new();
                let mut prev_end = None;
                for (aname, default, aspan) in &t.assoc_types {
                    let last = self.take_leading(
                        (aspan.line, aspan.col),
                        indent + 1,
                        &mut members,
                        prev_end,
                    );
                    Self::blank_before(&mut members, prev_end, last, aspan.line);
                    let mut line = match default {
                        Some(d) => format!("{pad}    type {aname} = {};", ty(d)),
                        None => format!("{pad}    type {aname};"),
                    };
                    self.take_trailing(
                        aspan.line,
                        aspan.end_pos().0,
                        (usize::MAX, usize::MAX),
                        indent + 1,
                        &mut line,
                    );
                    members.push_str(&line);
                    members.push('\n');
                    prev_end = Some(aspan.end_pos().0);
                }
                for m in &t.methods {
                    let last = self.take_leading(
                        (m.span.line, m.span.col),
                        indent + 1,
                        &mut members,
                        prev_end,
                    );
                    Self::blank_before(&mut members, prev_end, last, m.span.line);
                    let mut param_parts: Vec<String> = Vec::new();
                    for (n, t, span) in &m.params {
                        let mut part = self.take_inline_before((span.line, span.col), indent + 1);
                        part.push_str(&format!("{n}: {}", ty(t)));
                        param_parts.push(part);
                    }
                    let params = param_parts.join(", ");
                    let mut line = if m.async_postfix {
                        format!("{pad}    fn {}({params}) async -> {}", m.name, ty(&m.ret))
                    } else {
                        format!(
                            "{pad}    {}fn {}({}) -> {}",
                            if m.is_async { "async " } else { "" },
                            m.name,
                            params,
                            ty(&m.ret)
                        )
                    };
                    line.push_str(&self.clauses(&m.requires, &m.ensures, indent + 1));
                    line.push(';');
                    self.take_trailing(
                        m.span.line,
                        m.span.end_pos().0,
                        (usize::MAX, usize::MAX),
                        indent + 1,
                        &mut line,
                    );
                    members.push_str(&line);
                    members.push('\n');
                    prev_end = Some(m.span.end_pos().0);
                }
                self.take_leading(t.span.end_pos(), indent + 1, &mut members, prev_end);
                let tp = type_params(&t.type_params);
                if members.is_empty() {
                    format!(
                        "{} {}{tp} {{}}",
                        if t.is_interface { "interface" } else { "trait" },
                        t.name
                    )
                } else {
                    format!(
                        "{} {}{tp} {{\n{members}{pad}}}",
                        if t.is_interface { "interface" } else { "trait" },
                        t.name
                    )
                }
            }
            Item::Impl(im) => {
                let header = if im.companion {
                    format!("companion {}", im.type_name)
                } else {
                    match &im.trait_name {
                        Some(t) => format!("impl {} for {}", trait_use_display(t), im.type_name),
                        None => format!("impl {}", im.type_name),
                    }
                };
                let mut members = String::new();
                let mut prev_end = None;
                enum IMember<'a> {
                    Method(&'a FnDecl),
                    Static(&'a (String, TypeExpr, Expr, Span)),
                    Assoc(&'a (String, TypeExpr, Span)),
                }
                let mut imembers: Vec<(usize, usize, IMember)> = Vec::new();
                for m in &im.methods {
                    imembers.push((m.span.line, m.span.col, IMember::Method(m)));
                }
                for f in &im.companion_statics {
                    imembers.push((f.3.line, f.3.col, IMember::Static(f)));
                }
                for f in &im.assoc_types {
                    imembers.push((f.2.line, f.2.col, IMember::Assoc(f)));
                }
                imembers.sort_by_key(|(line, col, _)| (*line, *col));
                for (_, _, member) in imembers {
                    match member {
                        IMember::Method(m) => {
                            prev_end = self.member_fn(
                                m,
                                &member_prefix(m.vis, false, m.is_final, m.is_override),
                                false,
                                indent,
                                &mut members,
                                prev_end,
                            );
                        }
                        IMember::Assoc((name, t, span)) => {
                            let last = self.take_leading(
                                (span.line, span.col),
                                indent + 1,
                                &mut members,
                                prev_end,
                            );
                            Self::blank_before(&mut members, prev_end, last, span.line);
                            let mut line = format!("{pad}    type {name} = {};", ty(t));
                            self.take_trailing(
                                span.line,
                                span.end_pos().0,
                                (usize::MAX, usize::MAX),
                                indent + 1,
                                &mut line,
                            );
                            members.push_str(&line);
                            members.push('\n');
                            prev_end = Some(span.end_pos().0);
                        }
                        IMember::Static((name, t, init, span)) => {
                            let last = self.take_leading(
                                (span.line, span.col),
                                indent + 1,
                                &mut members,
                                prev_end,
                            );
                            Self::blank_before(&mut members, prev_end, last, span.line);
                            let mut line = format!(
                                "{pad}    static {name}: {} = {};",
                                ty(t),
                                self.expr(init, 0, indent + 1)
                            );
                            self.take_trailing(
                                span.line,
                                span.end_pos().0,
                                (usize::MAX, usize::MAX),
                                indent + 1,
                                &mut line,
                            );
                            members.push_str(&line);
                            members.push('\n');
                            prev_end = Some(span.end_pos().0);
                        }
                    }
                }
                self.take_leading(im.span.end_pos(), indent + 1, &mut members, prev_end);
                if members.is_empty() {
                    format!("{header} {{}}")
                } else {
                    format!("{header} {{\n{members}{pad}}}")
                }
            }
            Item::Class(c) => self.format_class(c, indent),
            Item::Actor(a) => {
                let tp = type_params(&a.type_params);
                // Fields and handlers interleaved as written.
                enum Member<'a> {
                    Field(&'a (String, TypeExpr, Span)),
                    Method(&'a FnDecl),
                }
                let mut members: Vec<(usize, usize, Member)> = Vec::new();
                for f in &a.fields {
                    members.push((f.2.line, f.2.col, Member::Field(f)));
                }
                for m in &a.methods {
                    members.push((m.span.line, m.span.col, Member::Method(m)));
                }
                members.sort_by_key(|(line, col, _)| (*line, *col));
                let mut body = String::new();
                let mut prev_end = None;
                for (_, _, member) in members {
                    match member {
                        Member::Field((name, t, span)) => {
                            let last = self.take_leading(
                                (span.line, span.col),
                                indent + 1,
                                &mut body,
                                prev_end,
                            );
                            Self::blank_before(&mut body, prev_end, last, span.line);
                            let mut line = format!("{pad}    {name}: {},", ty(t));
                            self.take_trailing(
                                span.line,
                                span.end_pos().0,
                                (usize::MAX, usize::MAX),
                                indent + 1,
                                &mut line,
                            );
                            body.push_str(&line);
                            body.push('\n');
                            prev_end = Some(span.end_pos().0);
                        }
                        Member::Method(m) => {
                            prev_end = self.member_fn(m, "", false, indent, &mut body, prev_end);
                        }
                    }
                }
                self.take_leading(a.span.end_pos(), indent + 1, &mut body, prev_end);
                if body.is_empty() {
                    format!("actor {}{tp} {{}}", a.name)
                } else {
                    format!("actor {}{tp} {{\n{body}{pad}}}", a.name)
                }
            }
            Item::Fn(f) => {
                let mut out = String::new();
                self.annotations(&f.annotations, indent, &mut out);
                out.push_str(&pad);
                out.push_str(&self.fn_decl(f, indent, false));
                out[pad.len()..].to_string()
            }
        }
    }

    fn format_class(&mut self, c: &ClassDecl, indent: usize) -> String {
        let pad = "    ".repeat(indent);
        let mut out = String::new();
        self.annotations(&c.annotations, indent, &mut out);
        out.push_str(&pad);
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
        if !c.type_params.is_empty() {
            out.push_str(&format!(
                "<{}>",
                c.type_params
                    .iter()
                    .map(|(n, b)| match b {
                        Some(bound) => format!("{n}: {}", trait_use_display(bound)),
                        None => n.clone(),
                    })
                    .collect::<Vec<_>>()
                    .join(", ")
            ));
        }
        if let Some((parent, _)) = &c.parent {
            out.push_str(&format!(" extends {parent}"));
            if !c.parent_args.is_empty() {
                out.push_str(&format!(
                    "<{}>",
                    c.parent_args.iter().map(ty).collect::<Vec<_>>().join(", ")
                ));
            }
        }
        if !c.implements.is_empty() {
            out.push_str(&format!(
                " implements {}",
                c.implements
                    .iter()
                    .map(|(n, _)| trait_use_display(n))
                    .collect::<Vec<_>>()
                    .join(", ")
            ));
        }
        // Fields, methods and invariants interleaved as written.
        enum Member<'a> {
            Field(&'a ClassField),
            Method(&'a ClassMethod),
            Invariant(&'a Expr),
        }
        let mut members: Vec<(usize, usize, Member)> = Vec::new();
        for f in &c.fields {
            members.push((f.span.line, f.span.col, Member::Field(f)));
        }
        for m in &c.methods {
            let start = start_with_annotations(&m.decl.annotations, m.decl.span);
            members.push((start.0, start.1, Member::Method(m)));
        }
        for inv in &c.invariants {
            members.push((inv.span.line, inv.span.col, Member::Invariant(inv)));
        }
        members.sort_by_key(|(line, col, _)| (*line, *col));
        let mut body = String::new();
        let mut prev_end = None;
        for (_, _, member) in members {
            match member {
                Member::Field(field) => {
                    let last = self.take_leading(
                        (field.span.line, field.span.col),
                        indent + 1,
                        &mut body,
                        prev_end,
                    );
                    Self::blank_before(&mut body, prev_end, last, field.span.line);
                    let mut line = format!("{pad}    ");
                    if field.vis_written {
                        line.push_str(field.vis.keyword());
                        line.push(' ');
                    }
                    if field.is_lazy {
                        line.push_str("lazy ");
                    }
                    if field.is_static {
                        line.push_str("static ");
                    }
                    line.push_str(&format!("{}: {}", field.name, ty(&field.ty)));
                    if let Some(default) = &field.default {
                        line.push_str(&format!(" = {}", self.expr(default, 0, indent + 1)));
                    }
                    line.push(',');
                    self.take_trailing(
                        field.span.line,
                        field.span.end_pos().0,
                        (usize::MAX, usize::MAX),
                        indent + 1,
                        &mut line,
                    );
                    body.push_str(&line);
                    body.push('\n');
                    prev_end = Some(field.span.end_pos().0);
                }
                Member::Method(method) => {
                    let vis = if method.vis_written {
                        Some(method.vis)
                    } else {
                        None
                    };
                    let prefix =
                        member_prefix(vis, method.is_abstract, method.is_final, method.is_override);
                    prev_end = self.member_fn(
                        &method.decl,
                        &prefix,
                        method.is_abstract,
                        indent,
                        &mut body,
                        prev_end,
                    );
                }
                Member::Invariant(inv) => {
                    let last = self.take_leading(
                        (inv.span.line, inv.span.col),
                        indent + 1,
                        &mut body,
                        prev_end,
                    );
                    Self::blank_before(&mut body, prev_end, last, inv.span.line);
                    let mut line = format!("{pad}    invariant {}", self.expr(inv, 0, indent + 1));
                    self.take_trailing(
                        inv.span.line,
                        inv.span.end_pos().0,
                        (usize::MAX, usize::MAX),
                        indent + 1,
                        &mut line,
                    );
                    body.push_str(&line);
                    body.push('\n');
                    prev_end = Some(inv.span.end_pos().0);
                }
            }
        }
        self.take_leading(c.span.end_pos(), indent + 1, &mut body, prev_end);
        if body.is_empty() {
            out.push_str(" {}");
        } else {
            out.push_str(&format!(" {{\n{body}{pad}}}"));
        }
        out[pad.len()..].to_string()
    }

    /// One method/property inside `impl`/`class`/`actor` at
    /// `indent + 1`, with leading/trailing comments and blank
    /// separation. Returns the member's end line.
    fn member_fn(
        &mut self,
        decl: &FnDecl,
        prefix: &str,
        is_abstract: bool,
        indent: usize,
        out: &mut String,
        prev_end: Option<usize>,
    ) -> Option<usize> {
        let start = start_with_annotations(&decl.annotations, decl.span);
        let last = self.take_leading(start, indent + 1, out, prev_end);
        Self::blank_before(out, prev_end, last, start.0);
        self.annotations(&decl.annotations, indent + 1, out);
        let pad = "    ".repeat(indent + 1);
        let mut text = format!(
            "{pad}{prefix}{}",
            self.fn_decl(decl, indent + 1, is_abstract)
        );
        self.take_trailing(
            decl.span.line,
            decl.span.end_pos().0,
            (usize::MAX, usize::MAX),
            indent + 1,
            &mut text,
        );
        out.push_str(&text);
        out.push('\n');
        Some(decl.span.end_pos().0)
    }

    /// Contract clauses, each on its own line indented one
    /// level past `indent`, with no trailing newline. Empty
    /// when there are no clauses.
    fn clauses(&mut self, requires: &[Expr], ensures: &[Expr], indent: usize) -> String {
        let mut out = String::new();
        let pad = "    ".repeat(indent + 1);
        for clause in requires {
            out.push('\n');
            out.push_str(&pad);
            out.push_str(&format!("requires {}", self.expr(clause, 0, indent + 1)));
        }
        for clause in ensures {
            out.push('\n');
            out.push_str(&pad);
            out.push_str(&format!("ensures {}", self.expr(clause, 0, indent + 1)));
        }
        out
    }

    /// A function/method/property declaration without leading
    /// annotations or indent pad on the first line. Abstract
    /// declarations end with `;` instead of a body.
    fn fn_decl(&mut self, f: &FnDecl, indent: usize, is_abstract: bool) -> String {
        // Computed properties are `$get$name` / `$set$name`.
        if let Some(prop) = f.name.strip_prefix("$get$") {
            let mut sig = format!("get {prop} -> {}", ty(&f.ret));
            sig.push_str(&self.clauses(&f.requires, &f.ensures, indent));
            if is_abstract {
                sig.push(';');
                return sig;
            }
            return self.sig_and_body(sig, f, indent);
        }
        if let Some(prop) = f.name.strip_prefix("$set$") {
            let (value_name, value_ty) = match f.params.get(1) {
                Some((n, t, _)) => (n.clone(), ty(t)),
                None => ("value".to_string(), "Int".to_string()),
            };
            let mut sig = format!("set {prop}({value_name}: {value_ty})");
            sig.push_str(&self.clauses(&f.requires, &f.ensures, indent));
            if is_abstract {
                sig.push(';');
                return sig;
            }
            return self.sig_and_body(sig, f, indent);
        }
        let mut param_parts: Vec<String> = Vec::new();
        for (i, (n, t, span)) in f.params.iter().enumerate() {
            // A comment inside the parameter list stays there,
            // before the parameter that followed it.
            let mut param = self.take_inline_before((span.line, span.col), indent);
            if f.variadic && i + 1 == f.params.len() {
                match t {
                    TypeExpr::List(inner, _) => param.push_str(&format!("{n}: ...{}", ty(inner))),
                    _ => param.push_str(&format!("{n}: {}", ty(t))),
                }
            } else {
                param.push_str(&format!("{n}: {}", ty(t)));
            }
            if let Some(Some(default)) = f.defaults.get(i) {
                param.push_str(&format!(" = {}", self.expr(default, 0, indent)));
            }
            param_parts.push(param);
        }
        let params = param_parts.join(", ");
        // A comment before the return type stays in the
        // signature, before the type that followed it.
        let ret_prefix =
            self.take_inline_before((ty_span(&f.ret).line, ty_span(&f.ret).col), indent);
        let tp = if f.type_params.is_empty() {
            String::new()
        } else {
            format!(
                "<{}>",
                f.type_params
                    .iter()
                    .map(|(n, b)| match b {
                        Some(bound) => format!("{n}: {}", trait_use_display(bound)),
                        None => n.clone(),
                    })
                    .collect::<Vec<_>>()
                    .join(", ")
            )
        };
        let generator = match f.generator {
            GeneratorKind::None => "",
            GeneratorKind::Eager => "generator ",
            GeneratorKind::Lazy => "lazy generator ",
        };
        let modifiers = format!(
            "{}{}{}{}{}",
            if f.is_pure { "pure " } else { "" },
            if f.is_inline { "inline " } else { "" },
            if f.is_noinline { "noinline " } else { "" },
            if f.is_tailrec { "tailrec " } else { "" },
            if f.is_static { "static " } else { "" }
        );
        // `init(params) { ... }` stays in its written form
        // (closure batch 12); semantics are `fn new -> Self`.
        let mut sig = if f.is_init {
            format!("{modifiers}init{tp}({params})")
        } else if f.async_postfix {
            format!(
                "{modifiers}{generator}fn {}{tp}({params}) async -> {ret_prefix}{}",
                f.name,
                ty(&f.ret)
            )
        } else {
            format!(
                "{modifiers}{generator}{}fn {}{tp}({params}) -> {ret_prefix}{}",
                if f.is_async { "async " } else { "" },
                f.name,
                ty(&f.ret)
            )
        };
        sig.push_str(&self.clauses(&f.requires, &f.ensures, indent));
        if is_abstract {
            sig.push(';');
            return sig;
        }
        self.sig_and_body(sig, f, indent)
    }

    /// Trailing comments in the signature (before the body
    /// block opens) stay with the declaration: they become
    /// the first comments inside the body, so a line comment
    /// cannot comment the opening brace out.
    fn take_signature_trailing(&mut self, f: &FnDecl) -> Vec<Comment> {
        let mut taken = Vec::new();
        while let Some(comment) = self.peek_comment() {
            if !comment.trailing
                || (comment.line, comment.col) >= (f.body.span.line, f.body.span.col)
            {
                break;
            }
            taken.push(comment.clone());
            self.next_comment += 1;
        }
        taken
    }

    /// `sig` + body block, with signature trailing comments
    /// as the first lines inside the body.
    fn sig_and_body(&mut self, sig: String, f: &FnDecl, indent: usize) -> String {
        let comments = self.take_signature_trailing(f);
        let body = self.block(&f.body, indent);
        if comments.is_empty() {
            return format!("{sig} {body}");
        }
        let pad = "    ".repeat(indent + 1);
        let mut inner = String::new();
        for comment in &comments {
            inner.push_str(&pad);
            inner.push_str(&render_comment(&comment.text, &pad));
            inner.push('\n');
        }
        if body == "{}" {
            let close = "    ".repeat(indent);
            return format!("{sig} {{\n{inner}{close}}}");
        }
        // Body is "{\n...}": insert after the opening brace.
        format!("{sig} {{\n{inner}{}", &body[2..])
    }

    fn block(&mut self, b: &Block, indent: usize) -> String {
        let pad = "    ".repeat(indent + 1);
        let close_pad = "    ".repeat(indent);
        let end_pos = b.span.end_pos();
        if b.stmts.is_empty() && b.tail.is_none() {
            // Comments inside an empty block stay inside it.
            let mut inner = String::new();
            self.take_leading(end_pos, indent + 1, &mut inner, None);
            if inner.is_empty() {
                return "{}".into();
            }
            return format!("{{\n{inner}{close_pad}}}");
        }
        let mut out = String::from("{\n");
        let mut prev_end: Option<usize> = None;
        for (index, stmt) in b.stmts.iter().enumerate() {
            let span = stmt_span(stmt);
            let last = self.take_leading((span.line, span.col), indent + 1, &mut out, prev_end);
            Self::blank_before(&mut out, prev_end, last, span.line);
            let mut text = format!("{pad}{}", self.stmt_str(stmt, indent + 1));
            let next_start = b
                .stmts
                .get(index + 1)
                .map(|next| {
                    let span = stmt_span(next);
                    (span.line, span.col)
                })
                .or_else(|| b.tail.as_ref().map(|tail| (tail.span.line, tail.span.col)))
                .unwrap_or(end_pos);
            self.take_trailing(
                span.line,
                span.end_pos().0,
                next_start,
                indent + 1,
                &mut text,
            );
            out.push_str(&text);
            out.push('\n');
            prev_end = Some(stmt_end_line(stmt));
        }
        if let Some(tail) = &b.tail {
            let span = tail.span;
            let last = self.take_leading((span.line, span.col), indent + 1, &mut out, prev_end);
            Self::blank_before(&mut out, prev_end, last, span.line);
            let mut text = format!("{pad}{}", self.expr_indent(tail, indent + 1));
            self.take_trailing(span.line, span.end_pos().0, end_pos, indent + 1, &mut text);
            out.push_str(&text);
            out.push('\n');
            prev_end = Some(span.end_pos().0);
        }
        // Standalone comments before the closing brace stay
        // inside the block.
        self.take_leading(end_pos, indent + 1, &mut out, prev_end);
        out.push_str(&close_pad);
        out.push('}');
        out
    }

    /// Loop contract clauses after a loop header, each on its
    /// own line indented one level past the loop statement.
    fn loop_clauses(
        &mut self,
        invariants: &[Expr],
        variant: &Option<Box<Expr>>,
        indent: usize,
    ) -> String {
        let mut out = String::new();
        let pad = "    ".repeat(indent + 1);
        for clause in invariants {
            out.push('\n');
            out.push_str(&pad);
            out.push_str(&format!("invariant {}", self.expr(clause, 0, indent + 1)));
        }
        if let Some(variant) = variant {
            out.push('\n');
            out.push_str(&pad);
            out.push_str(&format!("variant {}", self.expr(variant, 0, indent + 1)));
        }
        out
    }

    fn let_chain(&mut self, segs: &[LetChainSeg], indent: usize) -> String {
        segs.iter()
            .map(|seg| match seg {
                LetChainSeg::Pattern(pat, scrut) => {
                    format!("let {} = {}", pattern(pat), self.expr(scrut, 0, indent))
                }
                LetChainSeg::Cond(cond) => self.expr(cond, 0, indent),
            })
            .collect::<Vec<_>>()
            .join(" && ")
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
                    self.expr(target, 0, indent),
                    op,
                    self.expr_indent(value, indent)
                )
            }
            Stmt::GuardLet {
                name, value, els, ..
            } => format!(
                "guard let {name} = {} else {}",
                self.expr(value, 0, indent),
                self.block(els, indent)
            ),
            Stmt::LocalFn(decl) => self.fn_decl(decl, indent, false),
            Stmt::Expr(e) => match &e.kind {
                ExprKind::DeferExpr(_) => {
                    format!("{};", self.expr_indent(e, indent))
                }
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
                cond,
                body,
                label,
                is_loop,
                invariants,
                variant,
                ..
            } => {
                let prefix = label_prefix(label);
                let header = if *is_loop {
                    format!("{prefix}loop")
                } else {
                    format!("{prefix}while {}", self.expr(cond, 0, indent))
                };
                let clauses = self.loop_clauses(invariants, variant, indent);
                format!("{header}{clauses} {}", self.block(body, indent))
            }
            Stmt::For {
                name: var,
                from: start,
                to: end,
                inclusive,
                body,
                label,
                invariants,
                variant,
                ..
            } => {
                let header = format!(
                    "{}for {var} in {}{}{}",
                    label_prefix(label),
                    self.expr(start, 0, indent),
                    if *inclusive { "..=" } else { ".." },
                    self.expr(end, 0, indent)
                );
                let clauses = self.loop_clauses(invariants, variant, indent);
                format!("{header}{clauses} {}", self.block(body, indent))
            }
            Stmt::ForEach {
                name,
                iter,
                body,
                label,
                invariants,
                variant,
                ..
            } => {
                let header = format!(
                    "{}for {name} in {}",
                    label_prefix(label),
                    self.expr(iter, 0, indent)
                );
                let clauses = self.loop_clauses(invariants, variant, indent);
                format!("{header}{clauses} {}", self.block(body, indent))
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
            Stmt::IfLet {
                segs, then, els, ..
            } => {
                let mut s = format!(
                    "if {} {}",
                    self.let_chain(segs, indent),
                    self.block(then, indent)
                );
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
            Stmt::WhileLet {
                segs, body, label, ..
            } => {
                let prefix = label_prefix(label);
                format!(
                    "{prefix}while {} {}",
                    self.let_chain(segs, indent),
                    self.block(body, indent)
                )
            }
            Stmt::LetPattern {
                pattern: pat,
                mutable,
                value,
                els,
                ..
            } => {
                let kw = if *mutable { "var" } else { "let" };
                match els {
                    Some(els) => format!(
                        "{kw} {} = {} else {}",
                        pattern(pat),
                        self.expr(value, 0, indent),
                        self.block(els, indent)
                    ),
                    None => format!(
                        "{kw} {} = {};",
                        pattern(pat),
                        self.expr_indent(value, indent)
                    ),
                }
            }
            Stmt::If {
                cond, then, els, ..
            } => {
                let mut s = format!(
                    "if {} {}",
                    self.expr(cond, 0, indent),
                    self.block(then, indent)
                );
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
        let prefix = self.take_inline_before(expr_start(e), indent);
        let body = self.expr_indent_inner(e, indent);
        format!("{prefix}{body}")
    }

    fn expr_indent_inner(&mut self, e: &Expr, indent: usize) -> String {
        match &e.kind {
            ExprKind::Block(b) => self.block(b, indent),
            ExprKind::Defer(b) => format!("defer {}", self.block(b, indent)),
            ExprKind::DeferExpr(inner) => {
                format!("defer {}", self.expr(inner, 0, indent))
            }
            ExprKind::Guard { cond, els } => format!(
                "guard {} else {}",
                self.expr(cond, 0, indent),
                self.block(els, indent)
            ),
            ExprKind::Select(arms) => {
                let pad = "    ".repeat(indent + 1);
                let close = "    ".repeat(indent);
                let mut s = String::from("select {\n");
                let mut prev_end = None;
                for (index, arm) in arms.iter().enumerate() {
                    let last = self.take_leading(
                        (arm.span.line, arm.span.col),
                        indent + 1,
                        &mut s,
                        prev_end,
                    );
                    Self::blank_before(&mut s, prev_end, last, arm.span.line);
                    let mut line = pad.clone();
                    match &arm.kind {
                        SelectArmKind::Recv { binding, channel } => {
                            match binding {
                                Some(name) => line.push_str(&format!("{name} = ")),
                                None => line.push_str("_ = "),
                            }
                            line.push_str(&format!("{}.recv()", self.expr(channel, 9, indent)));
                        }
                        SelectArmKind::Send {
                            binding,
                            channel,
                            value,
                        } => {
                            if let Some(name) = binding {
                                line.push_str(&format!("{name} = "));
                            }
                            line.push_str(&format!(
                                "{}.send({})",
                                self.expr(channel, 9, indent),
                                self.expr(value, 0, indent)
                            ));
                        }
                        SelectArmKind::Timeout(ms) => {
                            line.push_str(&format!("timeout({})", self.expr(ms, 0, indent)))
                        }
                        SelectArmKind::Default => line.push_str("default"),
                    }
                    line.push_str(" => ");
                    line.push_str(&self.block(&arm.body, indent + 1));
                    line.push(',');
                    let next_start = arms
                        .get(index + 1)
                        .map(|next| (next.span.line, next.span.col))
                        .unwrap_or_else(|| e.span.end_pos());
                    self.take_trailing(
                        arm.span.line,
                        arm.span.end_pos().0,
                        next_start,
                        indent + 1,
                        &mut line,
                    );
                    s.push_str(&line);
                    s.push('\n');
                    prev_end = Some(arm.span.end_pos().0);
                }
                self.take_leading(e.span.end_pos(), indent + 1, &mut s, prev_end);
                s.push_str(&close);
                s.push('}');
                s
            }
            ExprKind::If(cond, then, els) => {
                format!(
                    "if {} {} else {}",
                    self.expr(cond, 0, indent),
                    self.block(then, indent),
                    self.block(els, indent)
                )
            }
            ExprKind::IfLet(segs, then, els) => {
                format!(
                    "if {} {} else {}",
                    self.let_chain(segs, indent),
                    self.block(then, indent),
                    self.block(els, indent)
                )
            }
            ExprKind::Match(scrut, arms) | ExprKind::When(scrut, arms) => {
                let kw = if matches!(e.kind, ExprKind::When(..)) {
                    "when"
                } else {
                    "match"
                };
                let pad = "    ".repeat(indent + 1);
                let close = "    ".repeat(indent);
                let mut s = format!("{kw} {} {{\n", self.expr(scrut, 0, indent));
                let mut prev_end = None;
                for (index, arm) in arms.iter().enumerate() {
                    let last = self.take_leading(
                        (arm.span.line, arm.span.col),
                        indent + 1,
                        &mut s,
                        prev_end,
                    );
                    Self::blank_before(&mut s, prev_end, last, arm.span.line);
                    let mut line = format!("{pad}{}", pattern(&arm.pattern));
                    if let Some(guard) = &arm.guard {
                        line.push_str(&format!(" if {}", self.expr(guard, 0, indent + 1)));
                    }
                    line.push_str(" => ");
                    match &arm.body {
                        ArmBody::Expr(e) => line.push_str(&self.expr_indent(e, indent + 1)),
                        ArmBody::Block(b) => line.push_str(&self.block(b, indent + 1)),
                    }
                    line.push(',');
                    let next_start = arms
                        .get(index + 1)
                        .map(|next| (next.span.line, next.span.col))
                        .unwrap_or_else(|| e.span.end_pos());
                    self.take_trailing(
                        arm.span.line,
                        arm.span.end_pos().0,
                        next_start,
                        indent + 1,
                        &mut line,
                    );
                    s.push_str(&line);
                    s.push('\n');
                    prev_end = Some(arm.span.end_pos().0);
                }
                self.take_leading(e.span.end_pos(), indent + 1, &mut s, prev_end);
                s.push_str(&close);
                s.push('}');
                s
            }
            _ => self.expr(e, 0, indent),
        }
    }

    fn expr(&mut self, e: &Expr, parent_prec: u8, indent: usize) -> String {
        // Intra-expression comments (closure12 stage 9): any
        // comment still pending before this sub-expression sat
        // inside the enclosing expression/argument list/header
        // and prints here, in place, instead of relocating to
        // trailing position on the enclosing statement.
        let prefix = self.take_inline_before(expr_start(e), indent);
        let body = self.expr_inner(e, parent_prec, indent);
        format!("{prefix}{body}")
    }

    fn expr_inner(&mut self, e: &Expr, parent_prec: u8, indent: usize) -> String {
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
            ExprKind::Float(n) => render_float64(*n),
            ExprKind::Bool(b) => b.to_string(),
            ExprKind::Str(s) => format!("\"{}\"", escape(s)),
            ExprKind::Interp(segs) => {
                let mut out = String::from("f\"");
                for seg in segs {
                    match seg {
                        InterpSeg::Text(t) => {
                            out.push_str(&escape(t).replace('{', "{{").replace('}', "}}"));
                        }
                        InterpSeg::Expr(inner) => {
                            out.push('{');
                            out.push_str(&self.expr(inner, 0, indent));
                            out.push('}');
                        }
                    }
                }
                out.push('"');
                out
            }
            ExprKind::Name(n) => n.clone(),
            ExprKind::TupleLit(items) => {
                if items.len() == 1 {
                    format!("({},)", self.expr(&items[0], 0, indent))
                } else {
                    format!(
                        "({})",
                        items
                            .iter()
                            .map(|i| self.expr(i, 0, indent))
                            .collect::<Vec<_>>()
                            .join(", ")
                    )
                }
            }
            ExprKind::Try(inner) => format!("{}?", self.expr(inner, 9, indent)),
            ExprKind::Yield(inner) => format!("yield {}", self.expr(inner, 0, indent)),
            ExprKind::YieldFrom(inner) => {
                format!("yield from {}", self.expr(inner, 0, indent))
            }
            ExprKind::MacroCall(name, args) => format!(
                "{name}!({})",
                args.iter()
                    .map(|a| self.expr(a, 0, indent))
                    .collect::<Vec<_>>()
                    .join(", ")
            ),
            ExprKind::NamedArg(name, value) => {
                format!("{name}: {}", self.expr(value, 0, indent))
            }
            ExprKind::Spread(inner) => format!("...{}", self.expr(inner, 9, indent)),
            ExprKind::IfLet(segs, then, els) => {
                format!(
                    "if {} {} else {}",
                    self.let_chain(segs, indent),
                    self.block(then, indent),
                    self.block(els, indent)
                )
            }
            ExprKind::SafeNav(recv, field, args) => match args {
                Some(args) => format!(
                    "{}?.{field}({})",
                    self.expr(recv, 9, indent),
                    args.iter()
                        .map(|a| self.expr(a, 0, indent))
                        .collect::<Vec<_>>()
                        .join(", ")
                ),
                None => format!("{}?.{field}", self.expr(recv, 9, indent)),
            },
            ExprKind::Coalesce(lhs, rhs) => {
                let s = format!(
                    "{} ?? {}",
                    self.expr(lhs, 1, indent),
                    self.expr(rhs, 1, indent)
                );
                if parent_prec > 1 {
                    format!("({s})")
                } else {
                    s
                }
            }
            ExprKind::SpreadList(items) => format!(
                "[{}]",
                items
                    .iter()
                    .map(|i| self.expr(i, 0, indent))
                    .collect::<Vec<_>>()
                    .join(", ")
            ),
            ExprKind::Await(inner) => format!("await {}", self.expr(inner, 9, indent)),
            ExprKind::Lambda { params, ret, body }
            | ExprKind::AsyncLambda { params, ret, body } => {
                let async_prefix = if matches!(e.kind, ExprKind::AsyncLambda { .. }) {
                    "async "
                } else {
                    ""
                };
                let mut ps_parts: Vec<String> = Vec::new();
                for (n, t, span) in params {
                    let mut part = self.take_inline_before((span.line, span.col), indent);
                    match t {
                        Some(t) => part.push_str(&format!("{n}: {}", ty(t))),
                        None => part.push_str(n),
                    }
                    ps_parts.push(part);
                }
                let ps = ps_parts.join(", ");
                let r = match ret {
                    Some(t) => format!(" -> {}", ty(t)),
                    None => String::new(),
                };
                match &body.kind {
                    ExprKind::Block(b) => {
                        format!("{async_prefix}|{ps}|{r} {}", self.block(b, indent))
                    }
                    _ => format!("{async_prefix}|{ps}|{r} {}", self.expr(body, 0, indent)),
                }
            }
            ExprKind::GenericCall(name, type_args, args) => {
                if let Some(method) = name.strip_prefix("$method$") {
                    if !args.is_empty() {
                        return format!(
                            "{}.{}::<{}>({})",
                            self.expr(&args[0], 0, indent),
                            method,
                            type_args.iter().map(ty).collect::<Vec<_>>().join(", "),
                            args[1..]
                                .iter()
                                .map(|a| self.expr(a, 0, indent))
                                .collect::<Vec<_>>()
                                .join(", ")
                        );
                    }
                }
                format!(
                    "{name}::<{}>({})",
                    type_args.iter().map(ty).collect::<Vec<_>>().join(", "),
                    args.iter()
                        .map(|a| self.expr(a, 0, indent))
                        .collect::<Vec<_>>()
                        .join(", ")
                )
            }
            ExprKind::ListLit(items) => format!(
                "[{}]",
                items
                    .iter()
                    .map(|i| self.expr(i, 0, indent))
                    .collect::<Vec<_>>()
                    .join(", ")
            ),
            ExprKind::Qualified(parts) => parts.join("::"),
            ExprKind::StructLit(name, fields) => {
                if fields.is_empty() {
                    format!("{name} {{}}")
                } else {
                    format!(
                        "{name} {{ {} }}",
                        fields
                            .iter()
                            .map(|(n, v, _)| format!("{n}: {}", self.expr(v, 0, indent)))
                            .collect::<Vec<_>>()
                            .join(", ")
                    )
                }
            }
            ExprKind::Call(callee, args) => format!(
                "{}({})",
                self.expr(callee, 9, indent),
                args.iter()
                    .map(|a| self.expr(a, 0, indent))
                    .collect::<Vec<_>>()
                    .join(", ")
            ),
            ExprKind::Field(recv, name) => format!("{}.{name}", self.expr(recv, 9, indent)),
            ExprKind::Index(recv, index) => {
                format!(
                    "{}[{}]",
                    self.expr(recv, 9, indent),
                    self.expr(index, 0, indent)
                )
            }
            ExprKind::Unary(op, inner) => {
                let prefix = match op {
                    UnOp::Neg => "-",
                    UnOp::Not => "!",
                    UnOp::Ref => "&",
                    UnOp::RefMut => "&mut ",
                    UnOp::BitNot => "~",
                };
                let s = format!("{prefix}{}", self.expr(inner, 9, indent));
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
                    self.expr(lhs, p, indent),
                    op_str(op),
                    self.expr(rhs, p + 1, indent)
                );
                if p < parent_prec {
                    format!("({s})")
                } else {
                    s
                }
            }
            ExprKind::Block(b) => self.block(b, indent),
            ExprKind::If(..)
            | ExprKind::Match(..)
            | ExprKind::When(..)
            | ExprKind::Defer(_)
            | ExprKind::DeferExpr(_)
            | ExprKind::Select(_)
            | ExprKind::Guard { .. } => self.expr_indent(e, indent),
        }
    }
}

fn type_params(params: &[String]) -> String {
    if params.is_empty() {
        String::new()
    } else {
        format!("<{}>", params.join(", "))
    }
}

fn label_prefix(label: &Option<String>) -> String {
    match label {
        Some(label) => format!("{label}: "),
        None => String::new(),
    }
}

/// Canonical member modifier order: visibility, `abstract`,
/// `final`, `override`, each followed by a space.
fn member_prefix(
    vis: Option<Visibility>,
    is_abstract: bool,
    is_final: bool,
    is_override: bool,
) -> String {
    let mut prefix = String::new();
    if let Some(vis) = vis {
        prefix.push_str(vis.keyword());
        prefix.push(' ');
    }
    if is_abstract {
        prefix.push_str("abstract ");
    }
    if is_final {
        prefix.push_str("final ");
    }
    if is_override {
        prefix.push_str("override ");
    }
    prefix
}

#[cfg(test)]
mod tests {
    use super::*;

    fn fmt(src: &str) -> String {
        let toks = crate::lexer::lex(src).unwrap();
        let prog = crate::parser::Parser::new(toks)
            .for_formatting()
            .parse_program()
            .unwrap();
        format_program_with_source(&prog, src)
    }

    #[test]
    fn metaprogramming_formats_as_written_and_idempotently() {
        let src = "@derive(Debug,Eq)\nstruct P{x:Int}\nmacro twice(x)=>x+x;\n\
                   fn f(a:Int,b:Int=2)->Int requires a>0 {return twice!(a)+b;}\n\
                   fn main()->Int{println(f(b:3,a:1));println(P{x:1}.debug());return 0;}\n";
        let once = fmt(src);
        assert!(once.contains("@derive(Debug, Eq)\nstruct P {"), "{once}");
        assert!(once.contains("macro twice(x) => x + x;"), "{once}");
        assert!(
            once.contains("fn f(a: Int, b: Int = 2) -> Int\n    requires a > 0 {"),
            "{once}"
        );
        assert!(once.contains("f(b: 3, a: 1)"), "{once}");
        assert_eq!(fmt(&once), once);
    }

    #[test]
    fn generator_and_actor_format_as_written() {
        let src = "generator fn g(n:Int)->Int{var i=0;while i<n{yield i;i+=1;}}\n\
                   actor A{v:Int,fn get(self:&Self)->Int{return self.v;}}\n\
                   fn main()->Int{println(g(2).len());return 0;}\n";
        let once = fmt(src);
        assert!(once.contains("generator fn g(n: Int) -> Int {"), "{once}");
        assert!(once.contains("yield i;"), "{once}");
        assert!(once.contains("actor A {"), "{once}");
        assert!(!once.contains('$'), "{once}");
        assert_eq!(fmt(&once), once);
    }

    #[test]
    fn comment_positions_are_preserved() {
        let src = "/// doc\nfn main() -> Int {\n    println(1); // trailing\n\n    // standalone\n    return 0;\n}\n";
        let once = fmt(src);
        assert!(once.contains("/// doc\nfn main()"), "{once}");
        assert!(
            once.contains("println(1); // trailing\n\n    // standalone\n    return 0;"),
            "{once}"
        );
        assert_eq!(fmt(&once), once);
    }

    #[test]
    fn intra_expression_comments_stay_in_place() {
        let src = "fn add(a: Int, /* second */ b: Int) -> Int { return a /* lhs */ + b; }\n\
                   fn main() -> Int { let xs = [1, /* two */ 2]; \
                   println(f\"v={/* hole */ xs[1]}\"); \
                   println(add(xs[0], // first\n xs[1])); return 0; }\n";
        let once = fmt(src);
        assert!(
            once.contains("fn add(a: Int, /* second */ b: Int)"),
            "{once}"
        );
        assert!(once.contains("return a + /* lhs */ b;"), "{once}");
        assert!(once.contains("[1, /* two */ 2]"), "{once}");
        assert!(once.contains("f\"v={/* hole */ xs[1]}\""), "{once}");
        assert!(once.contains("add(xs[0], // first\n"), "{once}");
        assert_eq!(fmt(&once), once);
    }

    #[test]
    fn invalid_metaprogramming_is_rejected() {
        let src = "fn main() -> Int { println(nope!(1)); return 0; }\n";
        let toks = crate::lexer::lex(src).unwrap();
        assert!(crate::parser::Parser::new(toks)
            .for_formatting()
            .parse_program()
            .is_err());
    }
}

/// `Converter$List$Int` -> `Converter<List<Int>>`.
fn trait_use_display(name: &str) -> String {
    // Multiple bounds `A + B` are stored joined with `+`.
    if name.contains('+') {
        return name
            .split('+')
            .map(trait_use_display)
            .collect::<Vec<_>>()
            .join(" + ");
    }
    let segments: Vec<&str> = name.split('$').collect();
    if segments.len() == 1 {
        return name.to_string();
    }
    fn decode(segments: &[&str], pos: &mut usize) -> String {
        let Some(name) = segments.get(*pos) else {
            return "?".to_string();
        };
        *pos += 1;
        match *name {
            "List" | "Option" | "Ref" => {
                format!("{name}<{}>", decode(segments, pos))
            }
            "Result" => {
                let a = decode(segments, pos);
                let b = decode(segments, pos);
                format!("Result<{a}, {b}>")
            }
            _ => name.to_string(),
        }
    }
    let mut pos = 1;
    let mut args = Vec::new();
    while pos < segments.len() {
        args.push(decode(&segments, &mut pos));
    }
    format!("{}<{}>", segments[0], args.join(", "))
}
