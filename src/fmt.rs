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
        source_lines: source.lines().map(|line| line.chars().collect()).collect(),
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
    // Closure16 stage 9: a long line with no breakable
    // bracket (a binary-operator chain) wraps at its
    // top-level operators instead of staying over width.
    wrap_at_operators(line).unwrap_or_else(|| line.to_string())
}

/// Wrap a long line at top-level (depth-0) binary
/// operators: `let x = a + b + c + ...;` breaks before an
/// operator, continuation lines indented one extra level,
/// segments packed greedily to the width. Only spaced
/// operators at bracket depth 0 outside strings, char
/// literals and block comments count, so generics
/// (`List<Int>`), ranges inside brackets and operator
/// text inside literals never break. The token stream is
/// unchanged, so semantics and idempotence hold exactly
/// as for bracket wrapping. `None` when there is no
/// top-level operator to break at.
fn wrap_at_operators(line: &str) -> Option<String> {
    const OPS: [&str; 16] = [
        " && ", " || ", " == ", " != ", " <= ", " >= ", " ?? ", " + ", " - ", " * ", " / ", " % ",
        " < ", " > ", " & ", " | ",
    ];
    let chars: Vec<char> = line.chars().collect();
    let mut breaks: Vec<usize> = Vec::new(); // char index of the space before the operator
    let mut depth = 0i32;
    let mut i = 0;
    while i < chars.len() {
        let c = chars[i];
        match c {
            '"' => {
                // Skip a string literal (f-string holes are
                // inside the quotes; breaking there would
                // need hole awareness, so the whole literal
                // is opaque here).
                i += 1;
                while i < chars.len() {
                    if chars[i] == '\\' {
                        i += 2;
                        continue;
                    }
                    if chars[i] == '"' {
                        i += 1;
                        break;
                    }
                    i += 1;
                }
                continue;
            }
            '\'' => {
                // Char literal `'x'` / `'\n'`: skip it so an
                // operator char inside is not a break point.
                if i + 2 < chars.len() && chars[i + 2] == '\'' {
                    i += 3;
                    continue;
                }
                if i + 3 < chars.len() && chars[i + 1] == '\\' && chars[i + 3] == '\'' {
                    i += 4;
                    continue;
                }
                i += 1;
                continue;
            }
            '/' if i + 1 < chars.len() && chars[i + 1] == '*' => {
                i += 2;
                while i + 1 < chars.len() && !(chars[i] == '*' && chars[i + 1] == '/') {
                    i += 1;
                }
                i = (i + 2).min(chars.len());
                continue;
            }
            '(' | '[' | '{' => depth += 1,
            ')' | ']' | '}' => depth -= 1,
            ' ' if depth == 0 => {
                let rest: String = chars[i..].iter().take(4).collect();
                if OPS.iter().any(|op| rest.starts_with(op)) {
                    breaks.push(i);
                }
            }
            _ => {}
        }
        i += 1;
    }
    if breaks.is_empty() {
        return None;
    }
    let indent_len = line.len() - line.trim_start().len();
    let indent = &line[..indent_len];
    let cont = format!("{indent}    ");
    let char_to_byte = |idx: usize| -> usize {
        line.char_indices()
            .nth(idx)
            .map(|(b, _)| b)
            .unwrap_or(line.len())
    };
    // Segments: head up to the first operator, then one
    // segment per operator (operator included, leading
    // space dropped; the join re-adds exactly one space
    // or the continuation indent).
    let mut segments: Vec<String> = Vec::new();
    segments.push(line[..char_to_byte(breaks[0])].to_string());
    for (n, at) in breaks.iter().enumerate() {
        let end = breaks.get(n + 1).copied().unwrap_or(chars.len());
        segments.push(line[char_to_byte(at + 1)..char_to_byte(end)].to_string());
    }
    let mut out_lines: Vec<String> = Vec::new();
    let mut current = segments[0].clone();
    for segment in &segments[1..] {
        if current.chars().count() + 1 + segment.chars().count() <= FMT_MAX_WIDTH {
            current.push(' ');
            current.push_str(segment);
        } else {
            out_lines.push(current);
            current = format!("{cont}{segment}");
        }
    }
    out_lines.push(current);
    if out_lines.len() < 2 {
        return None;
    }
    Some(out_lines.join("\n"))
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
    /// Source as char lines, so a pending comment can be
    /// told apart as inside the closing bracket of a
    /// parameter list (`f(a: Int /* c */)`) versus after
    /// it (`f(a: Int) /* c */ -> Int`); the AST records no
    /// closing-paren span (closure14 stage 9).
    source_lines: Vec<Vec<char>>,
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

    /// A comment after the last sub-expression of a bracketed
    /// construct (`compute(10, 20 /* c */)`, `[1, 2 /* c */]`)
    /// stays inside the brackets (closure13 stage 9; the
    /// parser records the closing bracket as the expression's
    /// end span). Returns "" or a leading-space fragment the
    /// caller prints before the closing bracket; a line
    /// comment continues on the next line so the bracket is
    /// not swallowed. Constructs with no recorded end span
    /// (synthetic expressions) claim nothing here.
    fn take_close_comment(&mut self, e: &Expr, indent: usize) -> String {
        if e.span.end_line == 0 {
            return String::new();
        }
        let inline = self.take_inline_before(e.span.end_pos(), indent);
        if inline.is_empty() {
            return String::new();
        }
        if inline.starts_with("//") {
            format!(" {inline}")
        } else {
            format!(" {}", inline.trim_end())
        }
    }

    /// Code (whitespace and comments stripped) in the
    /// source between the end of `comment` and `end_pos`,
    /// or `None` when either position is outside the
    /// recorded source.
    fn code_between(&self, comment: &Comment, end_pos: (usize, usize)) -> Option<String> {
        // End position (1-based line, col just past the
        // comment text).
        let (mut line, mut col) = if comment.end_line == comment.line {
            (comment.line, comment.col + comment.text.chars().count())
        } else {
            let last = comment.text.rsplit('\n').next().unwrap_or("");
            (comment.end_line, last.chars().count() + 1)
        };
        if end_pos.0 == 0 || (line, col) > end_pos {
            return None;
        }
        let mut code = String::new();
        while (line, col) < end_pos {
            let chars = self.source_lines.get(line - 1)?;
            if col > chars.len() {
                // Past end of line: the newline itself.
                line += 1;
                col = 1;
                continue;
            }
            let c = chars[col - 1];
            let next = chars.get(col).copied();
            if c == '/' && next == Some('/') {
                col = chars.len() + 1;
            } else if c == '/' && next == Some('*') {
                col += 2;
                loop {
                    let chars = self.source_lines.get(line - 1)?;
                    if col > chars.len() {
                        line += 1;
                        col = 1;
                        if (line, col) >= end_pos {
                            break;
                        }
                        continue;
                    }
                    if chars[col - 1] == '*' && chars.get(col) == Some(&'/') {
                        col += 2;
                        break;
                    }
                    col += 1;
                }
            } else {
                if !c.is_whitespace() {
                    code.push(c);
                }
                col += 1;
            }
        }
        Some(code)
    }

    /// A comment after the last parameter, before the
    /// closing bracket of the parameter list
    /// (`fn f(a: Int /* c */) -> Int`, `|a /* c */| x`,
    /// `fn(Int /* c */) -> Int`), stays inside the
    /// brackets (closure14 stage 9; it used to relocate
    /// before the return type). A comment after the
    /// closing bracket is not claimed here and keeps its
    /// place before the return type. Returns "" or a
    /// leading-space fragment printed before the bracket;
    /// a line comment continues on the next line.
    fn take_param_close_comment(
        &mut self,
        end_pos: (usize, usize),
        close: char,
        indent: usize,
    ) -> String {
        let mut out = String::new();
        while let Some(comment) = self.peek_comment() {
            if (comment.line, comment.col) >= end_pos {
                break;
            }
            let inside = match self.code_between(comment, end_pos) {
                Some(code) => {
                    code == close.to_string()
                        || code == format!("{close}->")
                        || code == format!("{close}async->")
                        || code == format!("{close}{{")
                        || code == format!("{close};")
                        // Closure15: untyped lambda with an
                        // expression body (`|y /* c */| y + 2`):
                        // the code up to the body starts with
                        // the closing pipe. A comment after the
                        // pipe has empty code before the body
                        // and is not claimed here.
                        || (close == '|' && code.starts_with('|'))
                }
                None => false,
            };
            if !inside {
                break;
            }
            let comment = comment.clone();
            self.next_comment += 1;
            if comment.text.starts_with("//") {
                out.push(' ');
                out.push_str(&comment.text);
                out.push('\n');
                out.push_str(&"    ".repeat(indent));
            } else {
                let pad = "    ".repeat(indent + 1);
                out.push(' ');
                out.push_str(&render_comment(&comment.text, &pad));
            }
        }
        out
    }

    /// A comment before the comma that follows the element
    /// just printed (`f(a: Int /* c */, b: Int)`,
    /// `compute(10 /* c */, 20)`, `[1 /* c */, 2]`) stays
    /// with that element, before its comma (closure16
    /// stage 9; it used to relocate before the next
    /// element). `next_pos` is where the next element
    /// starts: the comment is claimed only when the code
    /// between it and the next element starts with the
    /// comma, so a comment after the comma is not claimed
    /// here and keeps attaching to the next element.
    /// Returns "" or a leading-space fragment printed
    /// before the comma; a line comment continues on the
    /// next line, comma first.
    fn take_before_comma_comment(&mut self, next_pos: (usize, usize), indent: usize) -> String {
        let mut out = String::new();
        while let Some(comment) = self.peek_comment() {
            if (comment.line, comment.col) >= next_pos {
                break;
            }
            let before_comma = match self.code_between(comment, next_pos) {
                Some(code) => code.starts_with(','),
                None => false,
            };
            if !before_comma {
                break;
            }
            let comment = comment.clone();
            self.next_comment += 1;
            if comment.text.starts_with("//") {
                out.push(' ');
                out.push_str(&comment.text);
                out.push('\n');
                out.push_str(&"    ".repeat(indent + 1));
            } else {
                let pad = "    ".repeat(indent + 1);
                out.push(' ');
                out.push_str(&render_comment(&comment.text, &pad));
            }
        }
        out
    }

    /// A comment inside a pattern (`Some(/* c */ v) =>`,
    /// `let Some(/* c */ v) = o`) stays with the pattern
    /// (closure16 stage 9; patterns carry no spans, so it
    /// used to relocate before the value/body that
    /// followed). `boundary` is where the construct after
    /// the pattern starts (guard, arm body, or scrutinee)
    /// and `marker` is the code that must appear between
    /// the comment and that boundary for the comment to
    /// belong to the pattern: `=>` for a match arm, `if`
    /// at the end for a guarded arm, `=` at the end for a
    /// let-pattern. A comment after the marker (inside
    /// the guard/scrutinee) has none of it between itself
    /// and the boundary and is not claimed here. Returns
    /// "" or a leading-space fragment printed after the
    /// rendered pattern.
    fn take_pattern_comment(
        &mut self,
        boundary: (usize, usize),
        marker: &str,
        indent: usize,
    ) -> String {
        let mut out = String::new();
        while let Some(comment) = self.peek_comment() {
            if (comment.line, comment.col) >= boundary {
                break;
            }
            let in_pattern = match self.code_between(comment, boundary) {
                Some(code) => {
                    if marker == "=>" {
                        code.contains("=>")
                    } else {
                        code.ends_with(marker)
                    }
                }
                None => false,
            };
            if !in_pattern {
                break;
            }
            let comment = comment.clone();
            self.next_comment += 1;
            if comment.text.starts_with("//") {
                out.push(' ');
                out.push_str(&comment.text);
                out.push('\n');
                out.push_str(&"    ".repeat(indent + 1));
            } else {
                let pad = "    ".repeat(indent + 1);
                out.push(' ');
                out.push_str(&render_comment(&comment.text, &pad));
            }
        }
        out
    }

    /// A comment inside a type-parameter list
    /// (`fn f<T /* c */>(v: T)`, closure17 stage 9)
    /// stays inside the angle brackets; it used to
    /// relocate before the first parameter. `boundary`
    /// is where the parameter list (or return type, for
    /// a parameterless declaration) starts: the comment
    /// is claimed only when a `>` appears in the code
    /// between it and the boundary, so a comment before
    /// the first parameter itself is not claimed here.
    /// Returns "" or a leading-space fragment printed
    /// before the closing `>`.
    fn take_type_param_comment(&mut self, boundary: (usize, usize), indent: usize) -> String {
        let mut out = String::new();
        while let Some(comment) = self.peek_comment() {
            if (comment.line, comment.col) >= boundary {
                break;
            }
            let inside = match self.code_between(comment, boundary) {
                Some(code) => code.contains('>'),
                None => false,
            };
            if !inside {
                break;
            }
            let comment = comment.clone();
            self.next_comment += 1;
            if comment.text.starts_with("//") {
                out.push(' ');
                out.push_str(&comment.text);
                out.push('\n');
                out.push_str(&"    ".repeat(indent + 1));
            } else {
                let pad = "    ".repeat(indent + 1);
                out.push(' ');
                out.push_str(&render_comment(&comment.text, &pad));
            }
        }
        out
    }

    /// A comment after a declaration name, before the
    /// punctuation that follows it (`fn f /* c */ (a)`,
    /// `struct P /* c */ {`, `impl X /* c */ {`,
    /// closure20 stage 9) stays with the name; it used
    /// to relocate as a leading comment of the first
    /// member/parameter or a trailing comment of the
    /// whole item. `boundary` is where the first
    /// member/parameter (or the item end) starts and
    /// `markers` are the code prefixes that must follow
    /// the comment for it to belong to the header: a
    /// comment inside the body or parameter list has
    /// member/parameter code after it, not header
    /// punctuation, and is not claimed here. Returns ""
    /// or a leading-space fragment printed after the
    /// rendered name/header.
    fn take_decl_comment(
        &mut self,
        boundary: (usize, usize),
        markers: &[&str],
        indent: usize,
    ) -> String {
        let mut out = String::new();
        while let Some(comment) = self.peek_comment() {
            if (comment.line, comment.col) >= boundary {
                break;
            }
            let in_header = match self.code_between(comment, boundary) {
                Some(code) => markers.iter().any(|m| code.starts_with(m)),
                None => false,
            };
            if !in_header {
                break;
            }
            let comment = comment.clone();
            self.next_comment += 1;
            if comment.text.starts_with("//") {
                out.push(' ');
                out.push_str(&comment.text);
                out.push('\n');
                out.push_str(&"    ".repeat(indent + 1));
            } else {
                let pad = "    ".repeat(indent + 1);
                out.push(' ');
                out.push_str(&render_comment(&comment.text, &pad));
            }
        }
        out
    }

    /// A comment inside a declaration's type-parameter
    /// list (`struct P<T /* c */> {`, closure20 stage
    /// 9), claimed only when the code after it starts
    /// with the closing `>` — so a comment in a parent
    /// type argument list or before the first member
    /// is not stolen. Returns "" or a leading-space
    /// fragment printed before the closing `>`.
    fn take_tp_close_comment(&mut self, boundary: (usize, usize), indent: usize) -> String {
        self.take_decl_comment(boundary, &[">"], indent)
    }

    /// A comment after an enum variant (or its payload
    /// close), before its comma (`A /* c */,`,
    /// `B(Int /* c */),`, closure19 stage 9) stays
    /// with the variant, before the comma; it used to
    /// relocate after the comma as a trailing comment.
    /// `boundary` is the next variant's start (or the
    /// enum's end): claimed only when the code between
    /// the comment and the boundary starts with the
    /// variant's own punctuation, so a comment after
    /// the comma, or inside the payload before a
    /// payload comma, is not claimed here.
    fn take_variant_comment(
        &mut self,
        boundary: (usize, usize),
        has_payload: bool,
        indent: usize,
    ) -> String {
        let mut out = String::new();
        while let Some(comment) = self.peek_comment() {
            if (comment.line, comment.col) >= boundary {
                break;
            }
            let own = match self.code_between(comment, boundary) {
                Some(code) => {
                    if has_payload {
                        // Also the already-formatted form
                        // `B(Int) /* c */,`: code to the
                        // next variant is just the comma.
                        // A payload-internal comment
                        // (`B(Int /* c */, String)`) has
                        // the payload close in its code.
                        code.starts_with("),")
                            || code.starts_with(")}")
                            || code == ")"
                            || code == "}"
                            || (code.starts_with(',') && !code.contains(')'))
                    } else {
                        code.starts_with(',') || code.starts_with('}')
                    }
                }
                None => false,
            };
            if !own {
                break;
            }
            let comment = comment.clone();
            self.next_comment += 1;
            if comment.text.starts_with("//") {
                out.push(' ');
                out.push_str(&comment.text);
                out.push('\n');
                out.push_str(&"    ".repeat(indent + 1));
            } else {
                let pad = "    ".repeat(indent + 1);
                out.push(' ');
                out.push_str(&render_comment(&comment.text, &pad));
            }
        }
        out
    }

    /// Comma-joined sub-expressions, in source order (so
    /// intra-expression comments attach to the element that
    /// followed them; a comment before an element's comma
    /// stays with that element, closure16).
    fn expr_list(&mut self, items: &[Expr], indent: usize) -> String {
        let mut parts: Vec<String> = Vec::new();
        for (index, item) in items.iter().enumerate() {
            let mut part = self.expr(item, 0, indent);
            if let Some(next) = items.get(index + 1) {
                part.push_str(&self.take_before_comma_comment(expr_start(next), indent));
            }
            parts.push(part);
        }
        parts.join(", ")
    }

    /// Render a type, keeping comments inside it in place
    /// (`List</* c */ Int>`, `x: /* c */ Int`; closure13
    /// stage 9). Each sub-type claims the pending comments
    /// before its own span, in source order, exactly as
    /// sub-expressions do. The free `ty` remains the
    /// comment-free rendering for non-formatter callers.
    fn ty_c(&mut self, t: &TypeExpr, indent: usize) -> String {
        let span = ty_span(t);
        let prefix = self.take_inline_before((span.line, span.col), indent);
        let body = match t {
            TypeExpr::Named(n, _) => n.clone(),
            TypeExpr::Option(inner, _) => {
                format!("Option<{}>", self.ty_c(inner, indent))
            }
            TypeExpr::Result(a, b, _) => {
                let a = self.ty_c(a, indent);
                let b = self.ty_c(b, indent);
                format!("Result<{a}, {b}>")
            }
            TypeExpr::List(inner, _) => {
                format!("List<{}>", self.ty_c(inner, indent))
            }
            TypeExpr::Tuple(ts, _) => {
                let mut parts: Vec<String> = Vec::new();
                for t in ts {
                    parts.push(self.ty_c(t, indent));
                }
                if parts.len() == 1 {
                    format!("({},)", parts[0])
                } else {
                    format!("({})", parts.join(", "))
                }
            }
            TypeExpr::Generic(n, args, _) if n == "$dyn" => {
                let inner = self.ty_c(&args[0], indent);
                format!("dyn {}", trait_use_display(&inner))
            }
            TypeExpr::Generic(n, args, _) if n == "Array" && args.len() == 2 => {
                let elem = self.ty_c(&args[0], indent);
                let len = self.ty_c(&args[1], indent);
                format!(
                    "Array<{}, {}>",
                    elem,
                    len.strip_prefix("$const").unwrap_or(&len)
                )
            }
            TypeExpr::Generic(n, args, _) if n == "$assoc" => {
                let a = self.ty_c(&args[0], indent);
                let b = self.ty_c(&args[1], indent);
                format!("{a}::{b}")
            }
            TypeExpr::Generic(n, args, _) if n == "$async_fn" => {
                format!("async {}", self.ty_c(&args[0], indent))
            }
            TypeExpr::Generic(n, args, _) => {
                let mut parts: Vec<String> = Vec::new();
                for a in args {
                    parts.push(self.ty_c(a, indent));
                }
                format!("{}<{}>", n, parts.join(", "))
            }
            TypeExpr::Fn(params, ret, _) => {
                let mut parts: Vec<String> = Vec::new();
                for param in params {
                    parts.push(self.ty_c(param, indent));
                }
                let close = self.take_param_close_comment(
                    (ty_span(ret).line, ty_span(ret).col),
                    ')',
                    indent,
                );
                let ret = self.ty_c(ret, indent);
                format!("fn({}{}) -> {}", parts.join(", "), close, ret)
            }
            TypeExpr::Ref(mutable, inner, _) => {
                format!(
                    "&{}{}",
                    if *mutable { "mut " } else { "" },
                    self.ty_c(inner, indent)
                )
            }
        };
        format!("{prefix}{body}")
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

/// The first member start after `cur`, or `fallback` (the
/// container's closing brace) when `cur` is the last member.
/// Member trailing comments are bounded by it (closure13
/// stage 9) so a same-line comment inside the next member
/// is not stolen as the previous member's trailing comment.
fn next_member_start(
    starts: &[(usize, usize)],
    cur: (usize, usize),
    fallback: (usize, usize),
) -> (usize, usize) {
    starts
        .iter()
        .copied()
        .filter(|start| *start > cur)
        .min()
        .unwrap_or(fallback)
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
                // Closure19: `const X /* c */: Int`
                // keeps the comment with the name.
                let name_comment = self.take_pattern_comment(
                    (ty_span(&c.ty).line, ty_span(&c.ty).col),
                    ":",
                    indent,
                );
                let const_ty = self.ty_c(&c.ty, indent);
                let value = self.expr_indent(&c.value, indent);
                out.push_str(&format!(
                    "const {}{}: {} = {};",
                    c.name, name_comment, const_ty, value
                ));
                out[pad.len()..].to_string()
            }
            Item::TypeAlias(a) => {
                // Closure20: `type X /* c */ = Int`.
                let comment = self.take_pattern_comment(
                    (ty_span(&a.ty).line, ty_span(&a.ty).col),
                    "=",
                    indent,
                );
                let alias_ty = self.ty_c(&a.ty, indent);
                format!("type {}{} = {};", a.name, comment, alias_ty)
            }
            Item::Macro(m) => {
                // Closure20: `macro m /* c */ (x) => ...`
                // (a comment inside the parameter list has
                // `)=>` after it and is not claimed here).
                let comment = self.take_decl_comment(expr_start(&m.body), &["("], indent);
                let body = self.expr_indent(&m.body, indent);
                let params: Vec<String> = m
                    .params
                    .iter()
                    .enumerate()
                    .map(|(i, p)| {
                        if m.variadic && i + 1 == m.params.len() {
                            format!("{p}...")
                        } else {
                            p.clone()
                        }
                    })
                    .collect();
                format!(
                    "macro {}{}({}) => {};",
                    m.name,
                    comment,
                    params.join(", "),
                    body
                )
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
                let starts: Vec<(usize, usize)> = smembers
                    .iter()
                    .map(|(line, col, _)| (*line, *col))
                    .collect();
                // Closure20: header comments stay with
                // the struct name / type parameters.
                let header_boundary = starts.first().copied().unwrap_or_else(|| s.span.end_pos());
                let name_comment = if s.type_params.is_empty() {
                    String::new()
                } else {
                    self.take_decl_comment(header_boundary, &["<"], indent)
                };
                let tp_comment = if s.type_params.is_empty() {
                    String::new()
                } else {
                    self.take_tp_close_comment(header_boundary, indent)
                };
                let header_comment = self.take_decl_comment(header_boundary, &["{"], indent);
                let tp = tp_with_comment(tp, &tp_comment);
                for (_, _, member) in smembers {
                    let span = match &member {
                        SMember::Field((_, _, span)) => *span,
                        SMember::Special((_, _, _, _, span)) => *span,
                    };
                    // Leading comments first: building the line
                    // first let a special field's initializer
                    // claim them as intra-expression comments.
                    let last = self.take_leading(
                        (span.line, span.col),
                        indent + 1,
                        &mut members,
                        prev_end,
                    );
                    // An annotated field's effective start is
                    // its annotation, or a blank line would
                    // grow before it on every format pass.
                    let anns = match &member {
                        SMember::Field((fname, _, _)) => s
                            .member_annotations
                            .iter()
                            .find(|(n, _)| n == fname)
                            .map(|(_, anns)| anns.clone()),
                        SMember::Special(_) => None,
                    };
                    let start_line = anns
                        .as_ref()
                        .and_then(|a| a.first())
                        .map(|a| a.span.line)
                        .unwrap_or(span.line);
                    Self::blank_before(&mut members, prev_end, last, start_line);
                    if let Some(anns) = &anns {
                        self.annotations(anns, indent + 1, &mut members);
                    }
                    let mut line = match member {
                        SMember::Field((name, t, _)) => {
                            // Closure19: `x /* c */: Int`
                            // keeps the comment with the
                            // field name (closure18 did
                            // let/for bindings).
                            let comment = self.take_pattern_comment(
                                (ty_span(t).line, ty_span(t).col),
                                ":",
                                indent + 1,
                            );
                            format!("{}    {name}{comment}: {},", pad, self.ty_c(t, indent + 1))
                        }
                        SMember::Special((is_lazy, name, t, init, _)) => {
                            let comment = self.take_pattern_comment(
                                (ty_span(t).line, ty_span(t).col),
                                ":",
                                indent + 1,
                            );
                            let t = self.ty_c(t, indent + 1);
                            let init = self.expr(init, 0, indent + 1);
                            format!(
                                "{}    {}{name}{comment}: {} = {},",
                                pad,
                                if *is_lazy { "lazy " } else { "static " },
                                t,
                                init
                            )
                        }
                    };
                    self.take_trailing(
                        span.line,
                        span.end_pos().0,
                        next_member_start(&starts, (span.line, span.col), s.span.end_pos()),
                        indent + 1,
                        &mut line,
                    );
                    members.push_str(&line);
                    members.push('\n');
                    prev_end = Some(span.end_pos().0);
                }
                self.take_leading(s.span.end_pos(), indent + 1, &mut members, prev_end);
                if members.is_empty() {
                    out.push_str(&format!(
                        "struct {}{name_comment}{tp}{header_comment} {{}}",
                        s.name
                    ));
                } else {
                    out.push_str(&format!(
                        "struct {}{name_comment}{tp}{header_comment} {{\n{members}{pad}}}",
                        s.name
                    ));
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
                let starts: Vec<(usize, usize)> = e
                    .variants
                    .iter()
                    .map(|(_, _, span)| (span.line, span.col))
                    .collect();
                // Closure20: header comments stay with
                // the enum name / type parameters.
                let header_boundary = starts.first().copied().unwrap_or_else(|| e.span.end_pos());
                let name_comment = if e.type_params.is_empty() {
                    String::new()
                } else {
                    self.take_decl_comment(header_boundary, &["<"], indent)
                };
                let tp_comment = if e.type_params.is_empty() {
                    String::new()
                } else {
                    self.take_tp_close_comment(header_boundary, indent)
                };
                let header_comment = self.take_decl_comment(header_boundary, &["{"], indent);
                let tp = tp_with_comment(tp, &tp_comment);
                for (name, payload, span) in &e.variants {
                    let last = self.take_leading(
                        (span.line, span.col),
                        indent + 1,
                        &mut members,
                        prev_end,
                    );
                    let anns = e
                        .member_annotations
                        .iter()
                        .find(|(n, _)| n == name)
                        .map(|(_, anns)| anns.clone());
                    let start_line = anns
                        .as_ref()
                        .and_then(|a| a.first())
                        .map(|a| a.span.line)
                        .unwrap_or(span.line);
                    Self::blank_before(&mut members, prev_end, last, start_line);
                    if let Some(anns) = &anns {
                        self.annotations(anns, indent + 1, &mut members);
                    }
                    let boundary =
                        next_member_start(&starts, (span.line, span.col), e.span.end_pos());
                    let mut line = if payload.is_empty() {
                        let comment = self.take_variant_comment(boundary, false, indent + 1);
                        format!("{pad}    {name}{comment},")
                    } else {
                        let mut parts: Vec<String> = Vec::new();
                        for t in payload {
                            parts.push(self.ty_c(t, indent + 1));
                        }
                        let comment = self.take_variant_comment(boundary, true, indent + 1);
                        format!("{pad}    {name}({}){comment},", parts.join(", "))
                    };
                    self.take_trailing(
                        span.line,
                        span.end_pos().0,
                        next_member_start(&starts, (span.line, span.col), e.span.end_pos()),
                        indent + 1,
                        &mut line,
                    );
                    members.push_str(&line);
                    members.push('\n');
                    prev_end = Some(span.end_pos().0);
                }
                self.take_leading(e.span.end_pos(), indent + 1, &mut members, prev_end);
                if members.is_empty() {
                    out.push_str(&format!(
                        "enum {}{name_comment}{tp}{header_comment} {{}}",
                        e.name
                    ));
                } else {
                    out.push_str(&format!(
                        "enum {}{name_comment}{tp}{header_comment} {{\n{members}{pad}}}",
                        e.name
                    ));
                }
                out[pad.len()..].to_string()
            }
            Item::Trait(t) => {
                let mut members = String::new();
                let mut prev_end = None;
                let starts: Vec<(usize, usize)> = t
                    .assoc_types
                    .iter()
                    .map(|(_, _, span)| (span.line, span.col))
                    .chain(t.methods.iter().map(|m| (m.span.line, m.span.col)))
                    .collect();
                // Closure20: header comments stay with
                // the trait name / type parameters.
                let header_boundary = starts
                    .iter()
                    .min()
                    .copied()
                    .unwrap_or_else(|| t.span.end_pos());
                let name_comment = if t.type_params.is_empty() {
                    String::new()
                } else {
                    self.take_decl_comment(header_boundary, &["<"], indent)
                };
                let tp_comment = if t.type_params.is_empty() {
                    String::new()
                } else {
                    self.take_tp_close_comment(header_boundary, indent)
                };
                let header_comment = self.take_decl_comment(header_boundary, &["{"], indent);
                // Associated types and methods interleaved
                // as written (closure20): rendering all
                // associated types first relocated comments
                // of an earlier method onto a later type.
                enum TMember<'a> {
                    Assoc(&'a (String, Option<TypeExpr>, Span)),
                    Method(&'a TraitMethod),
                }
                let mut tmembers: Vec<(usize, usize, TMember)> = Vec::new();
                for a in &t.assoc_types {
                    tmembers.push((a.2.line, a.2.col, TMember::Assoc(a)));
                }
                for m in &t.methods {
                    tmembers.push((m.span.line, m.span.col, TMember::Method(m)));
                }
                tmembers.sort_by_key(|(line, col, _)| (*line, *col));
                for (_, _, member) in tmembers {
                    match member {
                        TMember::Assoc((aname, default, aspan)) => {
                            let last = self.take_leading(
                                (aspan.line, aspan.col),
                                indent + 1,
                                &mut members,
                                prev_end,
                            );
                            Self::blank_before(&mut members, prev_end, last, aspan.line);
                            // Closure20: `type X /* c */ = T;`
                            // and `type X /* c */;`.
                            let mut line = match default {
                                Some(d) => {
                                    let comment = self.take_pattern_comment(
                                        (ty_span(d).line, ty_span(d).col),
                                        "=",
                                        indent + 1,
                                    );
                                    format!(
                                        "{pad}    type {aname}{comment} = {};",
                                        self.ty_c(d, indent + 1)
                                    )
                                }
                                None => {
                                    let comment = self.take_decl_comment(
                                        next_member_start(
                                            &starts,
                                            (aspan.line, aspan.col),
                                            t.span.end_pos(),
                                        ),
                                        &[";"],
                                        indent + 1,
                                    );
                                    format!("{pad}    type {aname}{comment};")
                                }
                            };
                            self.take_trailing(
                                aspan.line,
                                aspan.end_pos().0,
                                next_member_start(
                                    &starts,
                                    (aspan.line, aspan.col),
                                    t.span.end_pos(),
                                ),
                                indent + 1,
                                &mut line,
                            );
                            members.push_str(&line);
                            members.push('\n');
                            prev_end = Some(aspan.end_pos().0);
                        }
                        TMember::Method(m) => {
                            let last = self.take_leading(
                                (m.span.line, m.span.col),
                                indent + 1,
                                &mut members,
                                prev_end,
                            );
                            Self::blank_before(&mut members, prev_end, last, m.span.line);
                            // Closure20: `fn m /* c */ (a: Int)`.
                            let name_boundary = m
                                .params
                                .first()
                                .map(|(_, _, span)| (span.line, span.col))
                                .unwrap_or((ty_span(&m.ret).line, ty_span(&m.ret).col));
                            let name_comment =
                                self.take_decl_comment(name_boundary, &["("], indent + 1);
                            let mut param_parts: Vec<String> = Vec::new();
                            for (index, (n, t, span)) in m.params.iter().enumerate() {
                                let mut part =
                                    self.take_inline_before((span.line, span.col), indent + 1);
                                let comment = self.take_pattern_comment(
                                    (ty_span(t).line, ty_span(t).col),
                                    ":",
                                    indent + 1,
                                );
                                let t = self.ty_c(t, indent + 1);
                                part.push_str(&format!("{n}{comment}: {}", t));
                                if let Some((_, _, next_span)) = m.params.get(index + 1) {
                                    part.push_str(&self.take_before_comma_comment(
                                        (next_span.line, next_span.col),
                                        indent + 1,
                                    ));
                                }
                                param_parts.push(part);
                            }
                            let close = self.take_param_close_comment(
                                (ty_span(&m.ret).line, ty_span(&m.ret).col),
                                ')',
                                indent + 1,
                            );
                            let params = format!("{}{}", param_parts.join(", "), close);
                            let ret = self.ty_c(&m.ret, indent + 1);
                            let mut line = if m.async_postfix {
                                format!(
                                    "{pad}    fn {}{name_comment}({params}) async -> {}",
                                    m.name, ret
                                )
                            } else {
                                format!(
                                    "{pad}    {}fn {}{name_comment}({}) -> {}",
                                    if m.is_async { "async " } else { "" },
                                    m.name,
                                    params,
                                    ret
                                )
                            };
                            line.push_str(&self.clauses(&m.requires, &m.ensures, indent + 1));
                            line.push(';');
                            self.take_trailing(
                                m.span.line,
                                m.span.end_pos().0,
                                next_member_start(
                                    &starts,
                                    (m.span.line, m.span.col),
                                    t.span.end_pos(),
                                ),
                                indent + 1,
                                &mut line,
                            );
                            members.push_str(&line);
                            members.push('\n');
                            prev_end = Some(m.span.end_pos().0);
                        }
                    }
                }
                self.take_leading(t.span.end_pos(), indent + 1, &mut members, prev_end);
                let tp = tp_with_comment(type_params(&t.type_params), &tp_comment);
                if members.is_empty() {
                    format!(
                        "{} {}{name_comment}{tp}{header_comment} {{}}",
                        if t.is_interface { "interface" } else { "trait" },
                        t.name
                    )
                } else {
                    format!(
                        "{} {}{name_comment}{tp}{header_comment} {{\n{members}{pad}}}",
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
                let starts: Vec<(usize, usize)> = imembers
                    .iter()
                    .map(|(_, _, member)| match member {
                        IMember::Method(m) => start_with_annotations(&m.annotations, m.span),
                        IMember::Static(f) => (f.3.line, f.3.col),
                        IMember::Assoc(f) => (f.2.line, f.2.col),
                    })
                    .collect();
                // Closure20: `impl X /* c */ {`.
                let header_boundary = starts.first().copied().unwrap_or_else(|| im.span.end_pos());
                let header_comment = self.take_decl_comment(header_boundary, &["{"], indent);
                for (_, _, member) in imembers {
                    match member {
                        IMember::Method(m) => {
                            let before = next_member_start(
                                &starts,
                                start_with_annotations(&m.annotations, m.span),
                                im.span.end_pos(),
                            );
                            prev_end = self.member_fn(
                                m,
                                &member_prefix(m.vis, false, m.is_final, m.is_override),
                                false,
                                indent,
                                &mut members,
                                prev_end,
                                before,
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
                            let comment = self.take_pattern_comment(
                                (ty_span(t).line, ty_span(t).col),
                                "=",
                                indent + 1,
                            );
                            let mut line = format!(
                                "{pad}    type {name}{comment} = {};",
                                self.ty_c(t, indent + 1)
                            );
                            self.take_trailing(
                                span.line,
                                span.end_pos().0,
                                next_member_start(
                                    &starts,
                                    (span.line, span.col),
                                    im.span.end_pos(),
                                ),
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
                            let comment = self.take_pattern_comment(
                                (ty_span(t).line, ty_span(t).col),
                                ":",
                                indent + 1,
                            );
                            let t = self.ty_c(t, indent + 1);
                            let init = self.expr(init, 0, indent + 1);
                            let mut line =
                                format!("{pad}    static {name}{comment}: {} = {};", t, init);
                            self.take_trailing(
                                span.line,
                                span.end_pos().0,
                                next_member_start(
                                    &starts,
                                    (span.line, span.col),
                                    im.span.end_pos(),
                                ),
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
                    format!("{header}{header_comment} {{}}")
                } else {
                    format!("{header}{header_comment} {{\n{members}{pad}}}")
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
                let starts: Vec<(usize, usize)> = members
                    .iter()
                    .map(|(_, _, member)| match member {
                        Member::Field(f) => (f.2.line, f.2.col),
                        Member::Method(m) => start_with_annotations(&m.annotations, m.span),
                    })
                    .collect();
                // Closure20: header comments stay with
                // the actor name / type parameters.
                let header_boundary = starts.first().copied().unwrap_or_else(|| a.span.end_pos());
                let name_comment = if a.type_params.is_empty() {
                    String::new()
                } else {
                    self.take_decl_comment(header_boundary, &["<"], indent)
                };
                let tp_comment = if a.type_params.is_empty() {
                    String::new()
                } else {
                    self.take_tp_close_comment(header_boundary, indent)
                };
                let header_comment = self.take_decl_comment(header_boundary, &["{"], indent);
                let tp = tp_with_comment(tp, &tp_comment);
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
                            let comment = self.take_pattern_comment(
                                (ty_span(t).line, ty_span(t).col),
                                ":",
                                indent + 1,
                            );
                            let mut line =
                                format!("{pad}    {name}{comment}: {},", self.ty_c(t, indent + 1));
                            self.take_trailing(
                                span.line,
                                span.end_pos().0,
                                next_member_start(&starts, (span.line, span.col), a.span.end_pos()),
                                indent + 1,
                                &mut line,
                            );
                            body.push_str(&line);
                            body.push('\n');
                            prev_end = Some(span.end_pos().0);
                        }
                        Member::Method(m) => {
                            let before = next_member_start(
                                &starts,
                                start_with_annotations(&m.annotations, m.span),
                                a.span.end_pos(),
                            );
                            prev_end =
                                self.member_fn(m, "", false, indent, &mut body, prev_end, before);
                        }
                    }
                }
                self.take_leading(a.span.end_pos(), indent + 1, &mut body, prev_end);
                if body.is_empty() {
                    format!("actor {}{name_comment}{tp}{header_comment} {{}}", a.name)
                } else {
                    format!(
                        "actor {}{name_comment}{tp}{header_comment} {{\n{body}{pad}}}",
                        a.name
                    )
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
        // Closure20: header comments stay with the
        // class name / type parameters / header end.
        // The type-parameter claim is skipped when the
        // parent takes type arguments, whose closing
        // `>` would otherwise be mistaken for it.
        let header_boundary = c
            .fields
            .iter()
            .map(|f| (f.span.line, f.span.col))
            .chain(
                c.methods
                    .iter()
                    .map(|m| start_with_annotations(&m.decl.annotations, m.decl.span)),
            )
            .chain(c.invariants.iter().map(|inv| (inv.span.line, inv.span.col)))
            .min()
            .unwrap_or_else(|| c.span.end_pos());
        let name_comment = if c.type_params.is_empty() {
            self.take_decl_comment(header_boundary, &["extends", "implements"], indent)
        } else {
            self.take_decl_comment(header_boundary, &["<"], indent)
        };
        let tp_comment = if c.type_params.is_empty() || !c.parent_args.is_empty() {
            String::new()
        } else {
            self.take_tp_close_comment(header_boundary, indent)
        };
        out.push_str(&format!("class {}{name_comment}", c.name));
        if !c.type_params.is_empty() {
            out.push_str(&format!(
                "<{}{tp_comment}>",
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
                let mut parts: Vec<String> = Vec::new();
                for t in &c.parent_args {
                    parts.push(self.ty_c(t, indent));
                }
                out.push_str(&format!("<{}>", parts.join(", ")));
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
        let header_comment =
            self.take_decl_comment(header_boundary, &["extends", "implements", "{"], indent);
        if !header_comment.is_empty() {
            out.push_str(&header_comment);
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
        let starts: Vec<(usize, usize)> =
            members.iter().map(|(line, col, _)| (*line, *col)).collect();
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
                    let comment = self.take_pattern_comment(
                        (ty_span(&field.ty).line, ty_span(&field.ty).col),
                        ":",
                        indent + 1,
                    );
                    let field_ty = self.ty_c(&field.ty, indent + 1);
                    line.push_str(&format!("{}{}: {}", field.name, comment, field_ty));
                    if let Some(default) = &field.default {
                        line.push_str(&format!(" = {}", self.expr(default, 0, indent + 1)));
                    }
                    line.push(',');
                    self.take_trailing(
                        field.span.line,
                        field.span.end_pos().0,
                        next_member_start(
                            &starts,
                            (field.span.line, field.span.col),
                            c.span.end_pos(),
                        ),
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
                    let before = next_member_start(
                        &starts,
                        start_with_annotations(&method.decl.annotations, method.decl.span),
                        c.span.end_pos(),
                    );
                    prev_end = self.member_fn(
                        &method.decl,
                        &prefix,
                        method.is_abstract,
                        indent,
                        &mut body,
                        prev_end,
                        before,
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
                        next_member_start(&starts, (inv.span.line, inv.span.col), c.span.end_pos()),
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
    #[allow(clippy::too_many_arguments)]
    fn member_fn(
        &mut self,
        decl: &FnDecl,
        prefix: &str,
        is_abstract: bool,
        indent: usize,
        out: &mut String,
        prev_end: Option<usize>,
        before: (usize, usize),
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
            before,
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
            let ret = self.ty_c(&f.ret, indent);
            let mut sig = format!("get {prop} -> {}", ret);
            sig.push_str(&self.clauses(&f.requires, &f.ensures, indent));
            if is_abstract {
                sig.push(';');
                return sig;
            }
            return self.sig_and_body(sig, f, indent);
        }
        if let Some(prop) = f.name.strip_prefix("$set$") {
            let (value_name, value_ty) = match f.params.get(1) {
                Some((n, t, _)) => {
                    let t = self.ty_c(t, indent);
                    (n.clone(), t)
                }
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
        // Closure20: `fn f /* c */ <T>(...)` and
        // `fn f<T> /* c */ (...)` stay with the name.
        let name_boundary = f
            .params
            .first()
            .map(|(_, _, span)| (span.line, span.col))
            .unwrap_or((ty_span(&f.ret).line, ty_span(&f.ret).col));
        let name_comment = if f.type_params.is_empty() {
            String::new()
        } else {
            self.take_decl_comment(name_boundary, &["<"], indent)
        };
        // Closure17: claim a type-parameter-list comment
        // before the parameter list claims it.
        let tp_comment = if f.type_params.is_empty() {
            String::new()
        } else {
            let boundary = f
                .params
                .first()
                .map(|(_, _, span)| (span.line, span.col))
                .unwrap_or((ty_span(&f.ret).line, ty_span(&f.ret).col));
            self.take_type_param_comment(boundary, indent)
        };
        let header_comment = self.take_decl_comment(name_boundary, &["("], indent);
        let mut param_parts: Vec<String> = Vec::new();
        for (i, (n, t, span)) in f.params.iter().enumerate() {
            // A comment inside the parameter list stays there,
            // before the parameter that followed it.
            let mut param = self.take_inline_before((span.line, span.col), indent);
            // Closure19: `a /* c */: Int` keeps the
            // comment with the parameter name.
            let comment = self.take_pattern_comment((ty_span(t).line, ty_span(t).col), ":", indent);
            if f.variadic && i + 1 == f.params.len() {
                match t {
                    TypeExpr::List(inner, _) => {
                        let inner = self.ty_c(inner, indent);
                        param.push_str(&format!("{n}{comment}: ...{}", inner));
                    }
                    _ => {
                        let t = self.ty_c(t, indent);
                        param.push_str(&format!("{n}{comment}: {}", t));
                    }
                }
            } else {
                let t = self.ty_c(t, indent);
                param.push_str(&format!("{n}{comment}: {}", t));
            }
            if let Some(Some(default)) = f.defaults.get(i) {
                param.push_str(&format!(" = {}", self.expr(default, 0, indent)));
            }
            if let Some((_, _, next_span)) = f.params.get(i + 1) {
                param.push_str(
                    &self.take_before_comma_comment((next_span.line, next_span.col), indent),
                );
            }
            param_parts.push(param);
        }
        // A comment after the last parameter, before `)`,
        // stays inside the parameter list (closure14).
        let close =
            self.take_param_close_comment((ty_span(&f.ret).line, ty_span(&f.ret).col), ')', indent);
        let params = format!("{}{}", param_parts.join(", "), close);
        // A comment before the return type stays in the
        // signature, before the type that followed it.
        let ret_prefix =
            self.take_inline_before((ty_span(&f.ret).line, ty_span(&f.ret).col), indent);
        let tp = if f.type_params.is_empty() {
            String::new()
        } else {
            format!(
                "<{}{}>",
                f.type_params
                    .iter()
                    .map(|(n, b)| match b {
                        Some(bound) => format!("{n}: {}", trait_use_display(bound)),
                        None => n.clone(),
                    })
                    .collect::<Vec<_>>()
                    .join(", "),
                tp_comment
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
        let ret = self.ty_c(&f.ret, indent);
        let mut sig = if f.is_init {
            format!("{modifiers}init{name_comment}{tp}{header_comment}({params})")
        } else if f.async_postfix {
            format!(
                "{modifiers}{generator}fn {}{name_comment}{tp}{header_comment}({params}) async -> {ret_prefix}{}",
                f.name, ret
            )
        } else {
            format!(
                "{modifiers}{generator}{}fn {}{name_comment}{tp}{header_comment}({params}) -> {ret_prefix}{}",
                if f.is_async { "async " } else { "" },
                f.name,
                ret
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
        let mut parts: Vec<String> = Vec::new();
        for seg in segs {
            match seg {
                LetChainSeg::Pattern(pat, scrut) => {
                    let pat = pattern(pat);
                    let comment = self.take_pattern_comment(expr_start(scrut), "=", indent);
                    parts.push(format!(
                        "let {pat}{comment} = {}",
                        self.expr(scrut, 0, indent)
                    ));
                }
                LetChainSeg::Cond(cond) => parts.push(self.expr(cond, 0, indent)),
            }
        }
        parts.join(" && ")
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
                // Closure18: a comment between the name
                // and its `:`/`=` stays there (`let x
                // /* c */ = 1`); it used to relocate
                // after the colon/equals, before the
                // type/value that followed.
                match t {
                    Some(t) => {
                        let span = ty_span(t);
                        let comment = self.take_pattern_comment((span.line, span.col), ":", indent);
                        let t = self.ty_c(t, indent);
                        let value = self.expr_indent(value, indent);
                        format!("{kw} {name}{comment}: {} = {};", t, value)
                    }
                    None => {
                        let comment = self.take_pattern_comment(expr_start(value), "=", indent);
                        format!(
                            "{kw} {name}{comment} = {};",
                            self.expr_indent(value, indent)
                        )
                    }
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
            } => {
                let comment = self.take_pattern_comment(expr_start(value), "=", indent);
                format!(
                    "guard let {name}{comment} = {} else {}",
                    self.expr(value, 0, indent),
                    self.block(els, indent)
                )
            }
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
                // Closure18: `for i /* c */ in 0..3`
                // keeps the comment with the binding;
                // it used to relocate after `in`.
                let comment = self.take_pattern_comment(expr_start(start), "in", indent);
                let header = format!(
                    "{}for {var}{comment} in {}{}{}",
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
                let comment = self.take_pattern_comment(expr_start(iter), "in", indent);
                let header = format!(
                    "{}for {name}{comment} in {}",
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
            } => {
                // Closure17: a comment inside the tuple
                // pattern stays with the pattern, like
                // the other pattern forms (closure16);
                // it used to relocate before the value.
                let comment = self.take_pattern_comment(expr_start(value), "=", indent);
                format!(
                    "{} ({}{}){} = {};",
                    if *mutable { "var" } else { "let" },
                    names.join(", "),
                    if names.len() == 1 { "," } else { "" },
                    comment,
                    self.expr_indent(value, indent)
                )
            }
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
                let pat = pattern(pat);
                let comment = self.take_pattern_comment(expr_start(value), "=", indent);
                match els {
                    Some(els) => {
                        let value = self.expr(value, 0, indent);
                        let els = self.block(els, indent);
                        format!("{kw} {pat}{comment} = {value} else {els}")
                    }
                    None => {
                        let value = self.expr_indent(value, indent);
                        format!("{kw} {pat}{comment} = {value};")
                    }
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
                    // A comment inside the pattern stays with
                    // the pattern (closure16), before the
                    // guard/body it used to relocate into.
                    let (boundary, marker) = match &arm.guard {
                        Some(guard) => (expr_start(guard), "if"),
                        None => (
                            match &arm.body {
                                ArmBody::Expr(body) => expr_start(body),
                                ArmBody::Block(block) => (block.span.line, block.span.col),
                            },
                            "=>",
                        ),
                    };
                    line.push_str(&self.take_pattern_comment(boundary, marker, indent + 1));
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
                    let item = self.expr(&items[0], 0, indent);
                    let close = self.take_close_comment(e, indent);
                    format!("({item},{close})")
                } else {
                    let items = self.expr_list(items, indent);
                    let close = self.take_close_comment(e, indent);
                    format!("({items}{close})")
                }
            }
            ExprKind::Try(inner) => format!("{}?", self.expr(inner, 9, indent)),
            ExprKind::Yield(inner) => format!("yield {}", self.expr(inner, 0, indent)),
            ExprKind::YieldFrom(inner) => {
                format!("yield from {}", self.expr(inner, 0, indent))
            }
            ExprKind::MacroCall(name, args) => {
                let args = self.expr_list(args, indent);
                let close = self.take_close_comment(e, indent);
                format!("{name}!({args}{close})")
            }
            ExprKind::NamedArg(name, value) => {
                let comment = self.take_pattern_comment(expr_start(value), ":", indent);
                format!("{name}{comment}: {}", self.expr(value, 0, indent))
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
                Some(args) => {
                    let recv = self.expr(recv, 9, indent);
                    let args = self.expr_list(args, indent);
                    let close = self.take_close_comment(e, indent);
                    format!("{recv}?.{field}({args}{close})")
                }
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
            ExprKind::SpreadList(items) => {
                let items = self.expr_list(items, indent);
                let close = self.take_close_comment(e, indent);
                format!("[{items}{close}]")
            }
            ExprKind::Await(inner) => format!("await {}", self.expr(inner, 9, indent)),
            ExprKind::Lambda { params, ret, body }
            | ExprKind::AsyncLambda { params, ret, body } => {
                let async_prefix = if matches!(e.kind, ExprKind::AsyncLambda { .. }) {
                    "async "
                } else {
                    ""
                };
                let mut ps_parts: Vec<String> = Vec::new();
                for (index, (n, t, span)) in params.iter().enumerate() {
                    let mut part = self.take_inline_before((span.line, span.col), indent);
                    match t {
                        Some(t) => {
                            let comment = self.take_pattern_comment(
                                (ty_span(t).line, ty_span(t).col),
                                ":",
                                indent,
                            );
                            let t = self.ty_c(t, indent);
                            part.push_str(&format!("{n}{comment}: {}", t));
                        }
                        None => part.push_str(n),
                    }
                    if let Some((_, _, next_span)) = params.get(index + 1) {
                        part.push_str(
                            &self
                                .take_before_comma_comment((next_span.line, next_span.col), indent),
                        );
                    }
                    ps_parts.push(part);
                }
                let end_pos = match ret {
                    Some(t) => (ty_span(t).line, ty_span(t).col),
                    // Closure15: a block body's span is the
                    // lambda's own opening `|` (synthetic), so
                    // an untyped lambda's last-parameter
                    // comment (`|x /* c */| { ... }`) was
                    // never claimed and relocated into the
                    // body. The block span is its `{`.
                    None => match &body.kind {
                        ExprKind::Block(b) => (b.span.line, b.span.col),
                        _ => (body.span.line, body.span.col),
                    },
                };
                let close = self.take_param_close_comment(end_pos, '|', indent);
                let ps = format!("{}{}", ps_parts.join(", "), close);
                let r = match ret {
                    Some(t) => {
                        let t = self.ty_c(t, indent);
                        format!(" -> {}", t)
                    }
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
                        let recv = self.expr(&args[0], 0, indent);
                        let mut parts: Vec<String> = Vec::new();
                        for t in type_args {
                            parts.push(self.ty_c(t, indent));
                        }
                        let rest = self.expr_list(&args[1..], indent);
                        let close = self.take_close_comment(e, indent);
                        return format!("{recv}.{method}::<{}>({rest}{close})", parts.join(", "));
                    }
                }
                let mut parts: Vec<String> = Vec::new();
                for t in type_args {
                    parts.push(self.ty_c(t, indent));
                }
                let args = self.expr_list(args, indent);
                let close = self.take_close_comment(e, indent);
                format!("{name}::<{}>({args}{close})", parts.join(", "))
            }
            ExprKind::ListLit(items) => {
                let items = self.expr_list(items, indent);
                let close = self.take_close_comment(e, indent);
                format!("[{items}{close}]")
            }
            ExprKind::Qualified(parts) => parts.join("::"),
            ExprKind::StructLit(name, fields) => {
                if fields.is_empty() {
                    let close = self.take_close_comment(e, indent);
                    if close.is_empty() {
                        format!("{name} {{}}")
                    } else {
                        format!("{name} {{{close} }}")
                    }
                } else {
                    let mut parts: Vec<String> = Vec::new();
                    for (index, (n, v, _)) in fields.iter().enumerate() {
                        // Closure19: `x /* c */: 1` keeps
                        // the comment with the field name;
                        // claim before the value renders.
                        let comment = self.take_pattern_comment(expr_start(v), ":", indent);
                        let v = self.expr(v, 0, indent);
                        let mut part = format!("{n}{comment}: {v}");
                        if let Some((_, next_v, _)) = fields.get(index + 1) {
                            part.push_str(
                                &self.take_before_comma_comment(expr_start(next_v), indent),
                            );
                        }
                        parts.push(part);
                    }
                    let close = self.take_close_comment(e, indent);
                    format!("{name} {{ {}{close} }}", parts.join(", "))
                }
            }
            ExprKind::Call(callee, args) => {
                let callee = self.expr(callee, 9, indent);
                let args = self.expr_list(args, indent);
                let close = self.take_close_comment(e, indent);
                format!("{callee}({args}{close})")
            }
            ExprKind::Field(recv, name) => format!("{}.{name}", self.expr(recv, 9, indent)),
            ExprKind::Index(recv, index) => {
                let recv = self.expr(recv, 9, indent);
                let index = self.expr(index, 0, indent);
                let close = self.take_close_comment(e, indent);
                format!("{recv}[{index}{close}]")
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

/// `tp` with a claimed type-parameter comment printed
/// before its closing `>` (closure20 stage 9).
fn tp_with_comment(tp: String, comment: &str) -> String {
    if comment.is_empty() || !tp.ends_with('>') {
        return tp;
    }
    format!("{}{}>", &tp[..tp.len() - 1], comment)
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
    fn binding_comments_stay_with_the_binding() {
        // Closure18 stage 9: let/for binding comments.
        let src = "fn main() -> Int {\n    let x /* one */ = 1;\n    var y /* two */: Int = 2;\n    for i /* idx */ in 0..3 { y = y + i; }\n    for v in /* iter */ [1] { y = y + v; }\n    println(x + y);\n    return 0;\n}\n";
        let once = fmt(src);
        assert!(once.contains("let x /* one */ = 1;"), "{once}");
        assert!(once.contains("var y /* two */: Int = 2;"), "{once}");
        assert!(once.contains("for i /* idx */ in 0..3"), "{once}");
        assert!(once.contains("for v in /* iter */ [1]"), "{once}");
        assert_eq!(fmt(&once), once);
    }

    #[test]
    fn name_comments_stay_with_the_name() {
        // Closure19 stage 9: field/parameter/init name
        // comments and enum variant comments.
        let src = "struct P { x /* fx */: Int, y: /* wy */ Int }\n\
                   enum E { A /* va */, B(Int /* vb */), C }\n\
                   const K /* kc */: Int = 3;\n\
                   fn f(a /* pa */: Int, b: Int) -> Int { return a + b; }\n\
                   fn main() -> Int { let p = P { x /* ix */: 1, y: 2 }; \
                   println(f(p.x, K)); return 0; }\n";
        let once = fmt(src);
        assert!(once.contains("x /* fx */: Int,"), "{once}");
        assert!(once.contains("y: /* wy */ Int,"), "{once}");
        assert!(once.contains("A /* va */,"), "{once}");
        assert!(once.contains("B(Int) /* vb */,"), "{once}");
        assert!(once.contains("const K /* kc */: Int = 3;"), "{once}");
        assert!(once.contains("fn f(a /* pa */: Int, b: Int)"), "{once}");
        assert!(once.contains("P { x /* ix */: 1, y: 2 }"), "{once}");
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
    fn member_and_closing_comments_stay_in_place() {
        // Closure13 stage 9: a same-line comment inside the
        // next member is not stolen as the previous member's
        // trailing comment, a comment after the last
        // sub-expression stays inside the brackets, and a
        // comment inside a type stays inside the type.
        let src = "struct S { x: Int, y: /* why */ Int }\n\
                   enum E { A, B(/* payload */ Int) }\n\
                   class C { a: Int, b: /* bee */ Int, }\n\
                   fn compute(a: Int, b: Int) -> Int { return a + b; }\n\
                   fn main() -> Int { let v = compute(10, 20 /* sum */); \
                   let xs: List</* elem */ Int> = [1, 2 /* last */]; \
                   println(v + xs[1]); return 0; }\n";
        let once = fmt(src);
        assert!(once.contains("x: Int,\n    y: /* why */ Int,"), "{once}");
        assert!(once.contains("A,\n    B(/* payload */ Int),"), "{once}");
        assert!(once.contains("a: Int,\n    b: /* bee */ Int,"), "{once}");
        assert!(once.contains("compute(10, 20 /* sum */)"), "{once}");
        assert!(once.contains("List</* elem */ Int>"), "{once}");
        assert!(once.contains("[1, 2 /* last */]"), "{once}");
        assert_eq!(fmt(&once), once);
    }

    #[test]
    fn last_parameter_comments_stay_inside_parens() {
        // Closure14 stage 9: a comment after the last
        // parameter before `)` stays inside the parameter
        // list (fn, empty params, line comment, lambda,
        // fn type); a comment after `)` stays before the
        // return type.
        let src = "fn add(a: Int, b: Int /* last */) -> Int { return a + b; }\n\
                   fn zero(/* none */) -> Int { return 0; }\n\
                   fn inc(a: Int // plus\n) -> Int { return a + 1; }\n\
                   fn after(a: Int) /* ret */ -> Int { return a; }\n\
                   fn main() -> Int { let g: fn(Int /* arg */) -> Int = inc; \n\
                   let f = |x: Int /* ex */| -> Int { return x + 1; }; \n\
                   println(add(f(zero()), g(after(1)))); return 0; }\n";
        let once = fmt(src);
        assert!(once.contains("fn add(a: Int, b: Int /* last */)"), "{once}");
        assert!(once.contains("fn zero( /* none */)"), "{once}");
        assert!(once.contains("fn inc(a: Int // plus\n)"), "{once}");
        assert!(once.contains("fn after(a: Int) -> /* ret */ Int"), "{once}");
        assert!(once.contains("fn(Int /* arg */) -> Int"), "{once}");
        assert!(once.contains("|x: Int /* ex */|"), "{once}");
        assert_eq!(fmt(&once), once);
        // Closure15: untyped lambda, block and expression
        // bodies; the comment stays inside the pipes.
        let src = "fn main() -> Int { let f = |x /* ex */| { return x + 1; }; \
                   let g = |y /* why */| y + 2; println(f(1) + g(2)); return 0; }\n";
        let once = fmt(src);
        assert!(once.contains("|x /* ex */|"), "{once}");
        assert!(once.contains("|y /* why */|"), "{once}");
        assert_eq!(fmt(&once), once);
    }

    #[test]
    fn before_comma_and_pattern_comments_stay_in_place() {
        // Closure16 stage 9: a comment before a comma stays
        // with the element before it (params, arguments,
        // list elements); a comment inside a pattern stays
        // with the pattern (match arm, if-let, let-else);
        // a long operator chain wraps at its operators.
        let src = "fn add(a: Int /* first */, b: Int) -> Int { return a + b; }\n\
                   fn main() -> Int { let xs = [1 /* one */, 2]; \
                   let o: Option<Int> = Option::Some(4); var total = add(10 /* ten */, xs[0]); \
                   match o { Some(/* inner */ v) => { total = total + v; }, None => {} }; \
                   if let Some(/* w */ w) = o { total = total + w; } \
                   var Some(/* z */ z) = o else { return 1; }; \
                   let long_value = 111111111 + 222222222 + 333333333 + 444444444 \
                   + 555555555 + 666666666 + 777777777 + 888888888; \
                   println(total + z + long_value); return 0; }\n";
        let once = fmt(src);
        assert!(
            once.contains("fn add(a: Int /* first */, b: Int)"),
            "{once}"
        );
        assert!(once.contains("[1 /* one */, 2]"), "{once}");
        assert!(once.contains("add(10 /* ten */, xs[0])"), "{once}");
        assert!(once.contains("Some(v) /* inner */ =>"), "{once}");
        assert!(once.contains("if let Some(w) /* w */ = o"), "{once}");
        assert!(once.contains("var Some(z) /* z */ = o else"), "{once}");
        assert!(
            once.lines().all(|line| line.chars().count() <= 100),
            "{once}"
        );
        assert!(once.contains("\n        + "), "{once}");
        assert_eq!(fmt(&once), once);
    }

    #[test]
    fn tuple_pattern_and_type_param_comments_stay_in_place() {
        // Closure17 stage 9: a comment inside a tuple
        // let-pattern stays with the pattern; a comment
        // inside a type-parameter list stays inside the
        // angle brackets.
        let src = "fn generic<T /* type */>(v: T) -> T { return v; }\n\
                   fn pair(p: (Int, Int)) -> Int { let (a /* first */, b) = p; return a + b; }\n\
                   fn main() -> Int { println(generic(pair((1, 2)))); return 0; }\n";
        let once = fmt(src);
        assert!(once.contains("fn generic<T /* type */>(v: T)"), "{once}");
        assert!(once.contains("let (a, b) /* first */ = p;"), "{once}");
        assert_eq!(fmt(&once), once);
    }

    #[test]
    fn declaration_name_comments_stay_with_the_name() {
        // Closure20 stage 9: fn/struct/enum/trait/impl/
        // class/actor/type/macro header comments.
        let src = "struct P /* sp */ { x: Int }\n\
                   struct Q<T /* qt */> { v: T }\n\
                   enum E /* ee */ { A, B }\n\
                   trait Tr /* tt */ { fn m /* mm */ (a: Int) -> Int; type X /* xx */; }\n\
                   impl P /* ip */ { fn get(self: &Self) -> Int { return self.x; } }\n\
                   class C /* cc */ { value: Int, }\n\
                   actor Ac /* aa */ { count: Int, }\n\
                   type Alias /* al */ = Int;\n\
                   macro twice /* tw */ (v) => v + v;\n\
                   fn f /* ff */ (a: Int) -> Int { return a; }\n\
                   fn g /* gg */ <T>(v: T) -> T { return v; }\n\
                   fn main() -> Int { println(f(1) + twice!(2)); return 0; }\n";
        let once = fmt(src);
        for want in [
            "struct P /* sp */ {",
            "struct Q<T /* qt */> {",
            "enum E /* ee */ {",
            "trait Tr /* tt */ {",
            "fn m /* mm */(a: Int) -> Int;",
            "type X /* xx */;",
            "impl P /* ip */ {",
            "class C /* cc */ {",
            "actor Ac /* aa */ {",
            "type Alias /* al */ = Int;",
            "macro twice /* tw */(v) => v + v;",
            "fn f /* ff */(a: Int) -> Int {",
            "fn g /* gg */<T>(v: T) -> T {",
        ] {
            assert!(once.contains(want), "missing {want:?} in:\n{once}");
        }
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
