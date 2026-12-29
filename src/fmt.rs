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
use crate::lexer::{raw_string_end, raw_string_hashes};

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
        fmt.insert_semi_tail(&mut text, item_span(item).end_pos(), 0);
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

/// Index just past the string literal at `chars[i]` --
/// plain `"..."`, interpolated `f"...{expr}..."` (holes
/// scanned as code, so nested plain/f/raw literals and
/// char literals inside them are skipped whole), or
/// Closure69-a raw `r"..."` / `r#"..."#` (no escapes, so
/// a backslash before the closing quote does not extend
/// it, and quotes inside hash delimiters are content).
/// `None` when no string literal starts there. An
/// unterminated literal (a multiline raw string seen one
/// line at a time) returns `chars.len()`.
fn skip_string_literal(chars: &[char], i: usize) -> Option<usize> {
    match chars.get(i) {
        Some('"') => Some(skip_plain_string(chars, i)),
        Some('f') if chars.get(i + 1) == Some(&'"') => Some(skip_fstring(chars, i)),
        Some('r') => {
            raw_string_end(chars, i).or_else(|| raw_string_hashes(chars, i).map(|_| chars.len()))
        }
        _ => None,
    }
}

fn skip_plain_string(chars: &[char], i: usize) -> usize {
    // chars[i] is the opening quote.
    let mut i = i + 1;
    while i < chars.len() {
        match chars[i] {
            '\\' => i += 2,
            '"' => return i + 1,
            '\n' => return i,
            _ => i += 1,
        }
    }
    i
}

fn skip_fstring(chars: &[char], i: usize) -> usize {
    // chars[i] is `f`, chars[i + 1] the opening quote.
    let mut i = i + 2;
    while i < chars.len() {
        match chars[i] {
            '\\' => i += 2,
            '"' => return i + 1,
            '\n' => return i,
            '{' if chars.get(i + 1) == Some(&'{') => i += 2,
            '}' if chars.get(i + 1) == Some(&'}') => i += 2,
            '{' => {
                i += 1;
                let mut depth = 1usize;
                while i < chars.len() && depth > 0 {
                    if let Some(end) = skip_string_literal(chars, i) {
                        i = end;
                        continue;
                    }
                    match chars[i] {
                        '\'' => {
                            i += 1;
                            while i < chars.len() && chars[i] != '\n' {
                                if chars[i] == '\\' {
                                    i += 2;
                                    continue;
                                }
                                let closed = chars[i] == '\'';
                                i += 1;
                                if closed {
                                    break;
                                }
                            }
                        }
                        '/' if chars.get(i + 1) == Some(&'*') => {
                            i = skip_block_comment(chars, i);
                        }
                        '/' if chars.get(i + 1) == Some(&'/') => {
                            while i < chars.len() && chars[i] != '\n' {
                                i += 1;
                            }
                        }
                        '{' => {
                            depth += 1;
                            i += 1;
                        }
                        '}' => {
                            depth -= 1;
                            i += 1;
                        }
                        _ => i += 1,
                    }
                }
            }
            _ => i += 1,
        }
    }
    i
}

/// Line wrapping (closure stage 9, extended closure21): a
/// formatted line longer than 100 columns is broken at the
/// first construct that can break, in order: a bracket,
/// brace or generic-angle list with top-level commas (one
/// element per line, closing bracket on its own line), a
/// top-level binary-operator chain, a method/field dot
/// chain, or a lambda parameter list between pipes.
/// Applied recursively to still-long resulting lines (a
/// long head or tail wraps at its own dots/operators).
/// A trailing line comment is detached, the code wrapped,
/// and the comment re-attached to the last line, so a
/// commented long line wraps like an uncommented one.
/// Lines inside a block comment, and a line that is only a
/// comment, are never touched: wrapping comment text
/// would corrupt it (closure21; it previously did).
/// Idempotent because the AST printer re-emits the
/// single-line form and this pass re-wraps it identically.
/// A line with nothing breakable (one long string literal,
/// one long name) stays long, honestly. A line carrying
/// any part of a raw string literal is never wrapped at
/// all: breaking inside it would change its value.
const FMT_MAX_WIDTH: usize = 100;

/// Index just past the block comment starting at
/// `chars[i..i + 2] == "/*"`, counting nesting
/// (closure53-a: block comments nest in the lexer, so
/// every formatter scanner must nest too, or it would
/// end the comment at the inner `*/` and corrupt the
/// rest). Returns `chars.len()` when unterminated.
fn skip_block_comment(chars: &[char], mut i: usize) -> usize {
    let mut depth = 0usize;
    while i < chars.len() {
        if chars[i] == '/' && chars.get(i + 1) == Some(&'*') {
            depth += 1;
            i += 2;
        } else if chars[i] == '*' && chars.get(i + 1) == Some(&'/') {
            depth -= 1;
            i += 2;
            if depth == 0 {
                break;
            }
        } else {
            i += 1;
        }
    }
    i
}

fn wrap_long_lines(text: &str) -> String {
    let mut out = String::new();
    let mut in_block_comment = 0usize;
    // Closure69-a + reconciliation: hash count of a multiline
    // raw string this line starts inside, if any. A line that
    // starts, ends, or merely carries any part of a raw literal
    // is emitted verbatim: wrapping or reindenting it could
    // insert a newline into the string's value (the wrapping
    // scanners do not know raw strings, so brackets, commas,
    // dots or comment markers inside one look like code).
    let mut in_raw: Option<usize> = None;
    for line in text.lines() {
        let (next_comment, next_raw, touched_raw) =
            line_state_after(line, in_block_comment, in_raw);
        if in_block_comment > 0 || touched_raw {
            out.push_str(line);
        } else {
            out.push_str(&wrap_one_line(line));
        }
        out.push('\n');
        in_block_comment = next_comment;
        in_raw = next_raw;
    }
    if !text.ends_with('\n') && out.ends_with('\n') {
        out.pop();
    }
    out
}

/// Block-comment nesting depth (closure53-a: comments nest),
/// multiline-raw-string hash count, and whether the line
/// carries any part of a raw literal, at the end of `line`
/// given the state it started in (Closure69-a: a raw literal
/// may span lines, and comment markers or quotes inside it
/// are content). Strings, char literals and line comments
/// are skipped so markers inside them do not flip the state.
fn line_state_after(
    line: &str,
    mut depth: usize,
    mut raw_hashes: Option<usize>,
) -> (usize, Option<usize>, bool) {
    let chars: Vec<char> = line.chars().collect();
    let mut touched_raw = raw_hashes.is_some();
    let mut i = 0;
    while i < chars.len() {
        if let Some(hashes) = raw_hashes {
            if chars[i] == '"' {
                let mut k = 0usize;
                while chars.get(i + 1 + k) == Some(&'#') {
                    k += 1;
                }
                if k >= hashes {
                    i += 1 + hashes;
                    raw_hashes = None;
                    continue;
                }
            }
            i += 1;
            continue;
        }
        if depth > 0 {
            if chars[i] == '/' && chars.get(i + 1) == Some(&'*') {
                depth += 1;
                i += 2;
            } else if chars[i] == '*' && chars.get(i + 1) == Some(&'/') {
                depth -= 1;
                i += 2;
            } else {
                i += 1;
            }
            continue;
        }
        match chars[i] {
            '"' | 'f' | 'r' if skip_string_literal(&chars, i).is_some() => {
                let end = skip_string_literal(&chars, i).unwrap();
                // A raw literal anywhere in the skipped span
                // (directly, or inside an f-string hole) makes
                // the line untouchable; one still open at end
                // of line carries its hash count forward.
                let mut j = i;
                while j < end.min(chars.len()) {
                    if chars[j] == 'r'
                        && (j == 0
                            || !(chars[j - 1].is_alphanumeric()
                                || chars[j - 1] == '_'))
                    {
                        if let Some(hashes) = raw_string_hashes(&chars, j) {
                            touched_raw = true;
                            if raw_string_end(&chars, j).is_none() {
                                return (depth, Some(hashes), true);
                            }
                        }
                    }
                    j += 1;
                }
                i = end;
            }
            '\'' if chars.get(i + 2) == Some(&'\'') => i += 3,
            '\'' if chars.get(i + 1) == Some(&'\\')
                && chars.get(i + 3) == Some(&'\'') =>
            {
                i += 4
            }
            '/' if chars.get(i + 1) == Some(&'/') => break,
            '/' if chars.get(i + 1) == Some(&'*') => {
                depth = 1;
                i += 2;
            }
            _ => i += 1,
        }
    }
    (depth, raw_hashes, touched_raw)
}

/// Byte index of a trailing `//` comment outside strings,
/// char literals and block comments, if any.
fn trailing_line_comment(line: &str) -> Option<usize> {
    let chars: Vec<(usize, char)> = line.char_indices().collect();
    let plain: Vec<char> = chars.iter().map(|(_, c)| *c).collect();
    let mut i = 0;
    while i < chars.len() {
        let (byte, c) = chars[i];
        match c {
            '"' | 'f' | 'r' if skip_string_literal(&plain, i).is_some() => {
                i = skip_string_literal(&plain, i).unwrap();
            }
            '\'' if chars.get(i + 2).map(|(_, c)| *c) == Some('\'') => i += 3,
            '\'' if chars.get(i + 1).map(|(_, c)| *c) == Some('\\')
                && chars.get(i + 3).map(|(_, c)| *c) == Some('\'') =>
            {
                i += 4
            }
            '/' if chars.get(i + 1).map(|(_, c)| *c) == Some('/') => return Some(byte),
            '/' if chars.get(i + 1).map(|(_, c)| *c) == Some('*') => {
                let mut comment_depth = 0usize;
                while i < chars.len() {
                    if chars[i].1 == '/' && chars.get(i + 1).map(|(_, c)| *c) == Some('*') {
                        comment_depth += 1;
                        i += 2;
                    } else if chars[i].1 == '*' && chars.get(i + 1).map(|(_, c)| *c) == Some('/') {
                        comment_depth -= 1;
                        i += 2;
                        if comment_depth == 0 {
                            break;
                        }
                    } else {
                        i += 1;
                    }
                }
            }
            _ => i += 1,
        }
    }
    None
}

fn wrap_one_line(line: &str) -> String {
    wrap_one_line_d(line, 0)
}

/// Depth-bounded wrapping: a pathological line whose
/// wrapped form keeps re-wrapping (found in std/toml.yev,
/// closure21) must not recurse until the stack overflows.
/// The bound is deterministic, so idempotence holds: the
/// printer re-emits the single-line form and this pass
/// re-wraps it to the same bounded result.
const FMT_WRAP_MAX_DEPTH: usize = 8;

fn wrap_one_line_d(line: &str, depth: usize) -> String {
    if depth > FMT_WRAP_MAX_DEPTH || line.chars().count() <= FMT_MAX_WIDTH {
        return line.to_string();
    }
    let trimmed = line.trim_start();
    if trimmed.starts_with("//") || (trimmed.starts_with("/*") && trimmed.ends_with("*/")) {
        // A comment-only line cannot wrap.
        return line.to_string();
    }
    if let Some(at) = trailing_line_comment(line) {
        let code = line[..at].trim_end();
        if code.chars().count() > FMT_MAX_WIDTH {
            let wrapped = wrap_code_line(code, depth);
            if wrapped != code {
                return format!("{wrapped} {}", &line[at..]);
            }
        }
        return line.to_string();
    }
    wrap_code_line(line, depth)
}

/// Wrap one long code line (no trailing line comment).
fn wrap_code_line(line: &str, depth: usize) -> String {
    // First bracket/brace/angle list with top-level commas.
    let bytes: Vec<char> = line.chars().collect();
    let mut i = 0;
    while i < bytes.len() {
        match bytes[i] {
            '"' | 'f' | 'r' if skip_string_literal(&bytes, i).is_some() => {
                i = skip_string_literal(&bytes, i).unwrap();
                continue;
            }
            '\'' if bytes.get(i + 2) == Some(&'\'') => {
                i += 3;
                continue;
            }
            '/' if bytes.get(i + 1) == Some(&'*') => {
                i = skip_block_comment(&bytes, i);
                continue;
            }
            '(' | '[' | '{' => {
                if let Some(wrapped) = try_wrap_at(line, &bytes, i, depth) {
                    return wrap_result_lines(&wrapped, depth);
                }
            }
            '<' if i > 0
                && (bytes[i - 1].is_alphanumeric()
                    || bytes[i - 1] == '_'
                    || bytes[i - 1] == '>')
                && bytes
                    .get(i + 1)
                    .is_some_and(|c| c.is_alphanumeric() || matches!(c, '_' | '&' | '(')) =>
            {
                if let Some(wrapped) = try_wrap_angle(line, &bytes, i, depth) {
                    return wrap_result_lines(&wrapped, depth);
                }
            }
            _ => {}
        }
        i += 1;
    }
    if let Some(wrapped) = wrap_at_operators(line) {
        return wrap_result_lines(&wrapped, depth);
    }
    if let Some(wrapped) = wrap_at_dots(line) {
        return wrap_result_lines(&wrapped, depth);
    }
    if let Some(wrapped) = wrap_lambda_params(line) {
        return wrap_result_lines(&wrapped, depth);
    }
    line.to_string()
}

/// Recursively wrap any still-long line of a wrapped
/// result (a long head before the bracket, a long tail
/// after it, a long segment). Each recursive call works
/// on a strictly shorter line than the original, so this
/// terminates; a line that cannot wrap stays as it is.
fn wrap_result_lines(text: &str, depth: usize) -> String {
    text.lines()
        .map(|line| {
            if line.chars().count() > FMT_MAX_WIDTH {
                wrap_one_line_d(line, depth + 1)
            } else {
                line.to_string()
            }
        })
        .collect::<Vec<_>>()
        .join("\n")
}

/// Wrap a long method/field chain at its top-level dots:
/// `let x = obj.first().second().third()...;` breaks
/// before a `.name`, continuation lines indented one
/// extra level, segments packed greedily to the width
/// (closure21 stage 9). Only dots at bracket depth 0
/// outside strings, char literals and block comments
/// count; ranges (`..`), spreads (`...`) and float
/// literals (`1.5`) never break. `?.` breaks before the
/// `?`. The token stream is unchanged.
fn wrap_at_dots(line: &str) -> Option<String> {
    let chars: Vec<char> = line.chars().collect();
    let mut breaks: Vec<usize> = Vec::new(); // char index of '.' or '?' of '?.'
    let mut depth = 0i32;
    let mut i = 0;
    while i < chars.len() {
        let c = chars[i];
        match c {
            '"' | 'f' | 'r' if skip_string_literal(&chars, i).is_some() => {
                i = skip_string_literal(&chars, i).unwrap();
                continue;
            }
            '\'' if chars.get(i + 2) == Some(&'\'') => {
                i += 3;
                continue;
            }
            '/' if chars.get(i + 1) == Some(&'*') => {
                i = skip_block_comment(&chars, i);
                continue;
            }
            '(' | '[' | '{' => depth += 1,
            ')' | ']' | '}' => depth -= 1,
            '.' if depth == 0 => {
                let prev = if i == 0 { None } else { Some(chars[i - 1]) };
                let next = chars.get(i + 1).copied();
                let safe_nav = prev == Some('?');
                let breakable = next.is_some_and(|n| n.is_alphanumeric() || n == '_')
                    && prev.is_some_and(|p| {
                        p.is_alphanumeric() || matches!(p, '_' | ')' | ']' | '?' | '>')
                    })
                    && !(prev.is_some_and(|p| p.is_ascii_digit())
                        && next.is_some_and(|n| n.is_ascii_digit()));
                if breakable {
                    breaks.push(if safe_nav { i - 1 } else { i });
                }
            }
            _ => {}
        }
        i += 1;
    }
    if breaks.len() < 2 {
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
    let mut segments: Vec<String> = Vec::new();
    segments.push(line[..char_to_byte(breaks[0])].to_string());
    for (n, at) in breaks.iter().enumerate() {
        let end = breaks.get(n + 1).copied().unwrap_or(chars.len());
        segments.push(line[char_to_byte(*at)..char_to_byte(end)].to_string());
    }
    let mut out_lines: Vec<String> = Vec::new();
    let mut current = segments[0].clone();
    for segment in &segments[1..] {
        if current.chars().count() + segment.chars().count() <= FMT_MAX_WIDTH {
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

/// Wrap a long lambda parameter list between its pipes:
/// `let f = |alpha: Int, beta: Int, ...| body;` breaks
/// one parameter per line, closing pipe starting the body
/// line (closure21 stage 9). Only a pipe in lambda
/// position (after `=`, `(`, `,`, `[`, `return` or
/// `async`) whose parameter text looks like a parameter
/// list counts, so or-patterns never break here.
fn wrap_lambda_params(line: &str) -> Option<String> {
    let chars: Vec<char> = line.chars().collect();
    let mut i = 0;
    while i < chars.len() {
        if let Some(end) = skip_string_literal(&chars, i) {
            i = end;
            continue;
        }
        if chars[i] == '/' && chars.get(i + 1) == Some(&'*') {
            i = skip_block_comment(&chars, i);
            continue;
        }
        if chars[i] != '|' || chars.get(i + 1) == Some(&'|') {
            i += 1;
            continue;
        }
        // Lambda position?
        let before: String = chars[..i].iter().collect();
        let before = before.trim_end();
        let lambda_pos = before.ends_with('=')
            || before.ends_with('(')
            || before.ends_with(',')
            || before.ends_with('[')
            || before.ends_with("return")
            || before.ends_with("async");
        if !lambda_pos {
            i += 1;
            continue;
        }
        // Find the closing pipe and top-level commas.
        let mut depth = 0i32;
        let mut angle = 0i32;
        let mut commas: Vec<usize> = Vec::new();
        let mut close: Option<usize> = None;
        let mut j = i + 1;
        while j < chars.len() {
            match chars[j] {
                '"' | 'f' | 'r' if skip_string_literal(&chars, j).is_some() => {
                    j = skip_string_literal(&chars, j).unwrap() - 1;
                }
                '(' | '[' | '{' => depth += 1,
                ')' | ']' | '}' => depth -= 1,
                '<' if j > 0 && (chars[j - 1].is_alphanumeric() || chars[j - 1] == '_') => {
                    angle += 1
                }
                '>' if angle > 0 => angle -= 1,
                ',' if depth == 0 && angle == 0 => commas.push(j),
                '|' if depth == 0 && chars.get(j + 1) != Some(&'|') => {
                    close = Some(j);
                    break;
                }
                ';' if depth == 0 => break,
                _ => {}
            }
            j += 1;
        }
        let close = close?;
        if commas.is_empty() {
            return None;
        }
        let params: String = chars[i + 1..close].iter().collect();
        if params.contains("=>") || params.contains('{') && !params.contains("fn(") {
            return None;
        }
        let char_to_byte = |idx: usize| -> usize {
            line.char_indices()
                .nth(idx)
                .map(|(b, _)| b)
                .unwrap_or(line.len())
        };
        let indent_len = line.len() - line.trim_start().len();
        let indent = &line[..indent_len];
        let arg_indent = format!("{indent}    ");
        let mut parts: Vec<String> = Vec::new();
        let mut start = i + 1;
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
        let mut out = String::new();
        out.push_str(&line[..char_to_byte(i + 1)]);
        out.push('\n');
        for (idx, part) in parts.iter().enumerate() {
            out.push_str(&arg_indent);
            out.push_str(part);
            if idx + 1 < parts.len() {
                out.push(',');
            }
            out.push('\n');
        }
        out.push_str(indent);
        out.push_str(&line[char_to_byte(close)..]);
        return Some(out);
    }
    None
}

/// Wrap a long generic type argument list at its angle
/// brackets: `Map<String, List<...>>` breaks one argument
/// per line like a call (closure21 stage 9). The opener
/// must touch the type name (`Map<`, never a spaced
/// comparison), and commas count only at angle depth 1
/// outside any bracket.
fn try_wrap_angle(line: &str, bytes: &[char], open: usize, wrap_depth: usize) -> Option<String> {
    let mut angle = 0i32;
    let mut depth = 0i32;
    let mut commas: Vec<usize> = Vec::new();
    let mut close: Option<usize> = None;
    let mut i = open;
    while i < bytes.len() {
        match bytes[i] {
            '"' | 'f' | 'r' if skip_string_literal(bytes, i).is_some() => {
                i = skip_string_literal(bytes, i).unwrap();
                continue;
            }
            '/' if bytes.get(i + 1) == Some(&'*') => {
                i = skip_block_comment(bytes, i);
                continue;
            }
            '<' if i > 0
                && (bytes[i - 1].is_alphanumeric()
                    || bytes[i - 1] == '_'
                    || bytes[i - 1] == '>') =>
            {
                angle += 1
            }
            '>' if angle > 0 => {
                angle -= 1;
                if angle == 0 {
                    close = Some(i);
                    break;
                }
            }
            '(' | '[' | '{' => depth += 1,
            ')' | ']' | '}' => {
                if depth == 0 {
                    return None;
                }
                depth -= 1;
            }
            ',' if angle == 1 && depth == 0 => commas.push(i),
            ';' if angle == 1 && depth == 0 => return None,
            _ => {}
        }
        i += 1;
    }
    let close = close?;
    if commas.is_empty() {
        return None;
    }
    Some(wrap_parts(line, open, close, &commas, wrap_depth))
}

/// Shared one-element-per-line rendering for bracket,
/// brace and angle wrapping: head through the opener,
/// each element indented one level (recursively wrapped
/// when still long), closing bracket with the tail.
fn wrap_parts(
    line: &str,
    open: usize,
    close: usize,
    commas: &[usize],
    wrap_depth: usize,
) -> String {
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
    for comma in commas {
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
    let head = &line[..char_to_byte(open + 1)];
    let tail = &line[char_to_byte(close)..];
    let mut out = String::new();
    out.push_str(head);
    out.push('\n');
    for (idx, part) in parts.iter().enumerate() {
        let arg_line = format!("{arg_indent}{part}");
        let wrapped = wrap_one_line_d(&arg_line, wrap_depth + 1);
        out.push_str(&wrapped);
        if idx + 1 < parts.len() {
            out.push(',');
        }
        out.push('\n');
    }
    out.push_str(indent);
    out.push_str(tail);
    out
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
    const OPS: [&str; 17] = [
        " && ", " || ", " == ", " != ", " <= ", " >= ", " ?? ", " |> ", " + ", " - ", " * ", " / ",
        " % ", " < ", " > ", " & ", " | ",
    ];
    let chars: Vec<char> = line.chars().collect();
    // Char index of the space before the operator, by
    // bracket depth: depth 0 preferred, depth 1 (inside a
    // single call/index bracket, e.g. a dot-chain
    // continuation `.push("a" + "b" + ...)`) as fallback
    // (closure21 stage 9).
    let mut breaks_by_depth: [Vec<usize>; 2] = [Vec::new(), Vec::new()];
    let mut depth = 0i32;
    let mut i = 0;
    while i < chars.len() {
        let c = chars[i];
        match c {
            '"' | 'f' | 'r' if skip_string_literal(&chars, i).is_some() => {
                i = skip_string_literal(&chars, i).unwrap();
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
                i = skip_block_comment(&chars, i);
                continue;
            }
            '(' | '[' | '{' => depth += 1,
            ')' | ']' | '}' => depth -= 1,
            ' ' if (0..=1).contains(&depth) => {
                let rest: String = chars[i..].iter().take(4).collect();
                if OPS.iter().any(|op| rest.starts_with(op)) {
                    breaks_by_depth[depth as usize].push(i);
                }
            }
            _ => {}
        }
        i += 1;
    }
    let breaks = if !breaks_by_depth[0].is_empty() {
        breaks_by_depth.into_iter().next().expect("depth 0")
    } else {
        breaks_by_depth.into_iter().nth(1).expect("depth 1")
    };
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

/// Try wrapping at the bracket/brace at `open`: its
/// matching close must hold a top-level comma. A brace
/// list (struct literal/pattern, import names) wraps
/// like a call (closure21 stage 9); a brace holding a
/// top-level `;` is a block, never a list, and is left
/// alone. Strings, char literals and block comments are
/// skipped, so commas inside them never split.
fn try_wrap_at(line: &str, bytes: &[char], open: usize, wrap_depth: usize) -> Option<String> {
    let open_c = bytes[open];
    let close_c = match open_c {
        '(' => ')',
        '[' => ']',
        '{' => '}',
        _ => return None,
    };
    let mut depth = 0i32;
    let mut angle = 0i32;
    let mut commas: Vec<usize> = Vec::new();
    let mut close: Option<usize> = None;
    let mut i = open;
    while i < bytes.len() {
        match bytes[i] {
            '"' | 'f' | 'r' if skip_string_literal(bytes, i).is_some() => {
                i = skip_string_literal(bytes, i).unwrap();
                continue;
            }
            '\'' if bytes.get(i + 2) == Some(&'\'') => {
                i += 3;
                continue;
            }
            '/' if bytes.get(i + 1) == Some(&'*') => {
                i = skip_block_comment(bytes, i);
                continue;
            }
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
                    if bytes[i] != close_c {
                        return None;
                    }
                    close = Some(i);
                    break;
                }
            }
            ',' if depth == 1 && angle == 0 => commas.push(i),
            ';' if depth == 1 && open_c == '{' => return None,
            _ => {}
        }
        i += 1;
    }
    let close = close?;
    if commas.is_empty() {
        return None;
    }
    let char_to_byte = |idx: usize| -> usize {
        line.char_indices()
            .nth(idx)
            .map(|(b, _)| b)
            .unwrap_or(line.len())
    };
    // An empty element (trailing comma) is not a list to
    // break: `f(a,)` canonical form has none, but a
    // one-element tuple `(a,)` must not wrap either.
    let mut start = open + 1;
    for comma in &commas {
        if line[char_to_byte(start)..char_to_byte(*comma)]
            .trim()
            .is_empty()
        {
            return None;
        }
        start = comma + 1;
    }
    if line[char_to_byte(start)..char_to_byte(close)]
        .trim()
        .is_empty()
    {
        return None;
    }
    Some(wrap_parts(line, open, close, &commas, wrap_depth))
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
        | ExprKind::Pipeline(lhs, _)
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
        Item::Trait(t) => &t.annotations,
        Item::TypeAlias(a) => &a.annotations,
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

/// Effective start of a statement: an expression
/// statement's span sits on its operator/callee token, so
/// a dot-wrapped call (`session.audit` newline `.push(..)`)
/// would otherwise look like it starts a line later and
/// invent a blank line before it on the second format
/// (closure21 stage 9).
fn stmt_start(stmt: &Stmt) -> (usize, usize) {
    match stmt {
        Stmt::Expr(e) => expr_start(e),
        // Closure53-a: an assignment's span sits on its
        // place's last token, so a multi-line place
        // (`(match n { _ => a }).x = 5`) looked like it
        // started lines later and invented a blank line
        // before it on the second format.
        Stmt::Assign { place, .. } => expr_start(place),
        Stmt::LocalFn(decl) => start_with_annotations(&decl.annotations, decl.span),
        _ => {
            let span = stmt_span(stmt);
            (span.line, span.col)
        }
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
            } else if c == '"'
                || (c == 'f' && self.peek(1) == Some('"'))
                || (c == 'r' && raw_string_hashes(&self.chars, self.i).is_some())
            {
                self.scan_string(c == 'f');
            } else if c == '\'' {
                // Character literal: `'/'`, `'\''`, `'\u{7d}'`,
                // … (closure50-a: the old scan only skipped the
                // 3/4-char forms, so a brace inside a longer
                // escape miscounted an f-string hole). YEV has
                // no lifetime syntax, so `'` in code always
                // opens a character literal; scan to its
                // closing quote, honouring backslash escapes,
                // and stop at a newline (unterminated literal,
                // which the parser reports).
                self.code_on_line = true;
                self.i += 1;
                while self.i < self.chars.len() {
                    let ch = self.chars[self.i];
                    self.i += 1;
                    if ch == '\\' && self.i < self.chars.len() {
                        self.i += 1;
                    } else if ch == '\'' || ch == '\n' {
                        break;
                    }
                }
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
                // Closure53-a: block comments nest.
                let mut comment_depth = 0usize;
                while self.i < self.chars.len() {
                    if self.chars[self.i] == '/' && self.peek(1) == Some('*') {
                        comment_depth += 1;
                        text.push_str("/*");
                        self.i += 2;
                        continue;
                    }
                    if self.chars[self.i] == '*' && self.peek(1) == Some('/') {
                        comment_depth -= 1;
                        text.push_str("*/");
                        self.i += 2;
                        if comment_depth == 0 {
                            break;
                        }
                        continue;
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
        if self.chars.get(self.i) == Some(&'r') {
            // Closure69-a: raw literal; comment markers and
            // braces inside are content, and it may span
            // lines, so line tracking advances through it.
            let end = raw_string_end(&self.chars, self.i).unwrap_or(self.chars.len());
            while self.i < end {
                if self.chars[self.i] == '\n' {
                    self.line += 1;
                    self.i += 1;
                    self.line_start = self.i;
                    self.code_on_line = false;
                } else {
                    self.i += 1;
                }
            }
            self.code_on_line = true;
            return;
        }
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

/// One `where` bound segment lifted out of the comment
/// queue (closure23 stage 9; see `extract_where`).
struct WhereSegment {
    param: String,
    tokens: Vec<String>,
    comments: Vec<(usize, Comment)>,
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

    /// Position just past the raw literal opening at
    /// `(line, col)` (1-based), scanning across lines, or
    /// `None` when no raw literal opens there or it is
    /// unterminated (Closure69-a).
    fn skip_raw_source(&self, line: usize, col: usize) -> Option<(usize, usize)> {
        let text = self.source_lines.get(line.checked_sub(1)?)?;
        let hashes = raw_string_hashes(text, col.checked_sub(1)?)?;
        let mut l = line;
        let mut start = col - 1 + 1 + hashes + 1;
        loop {
            let text = self.source_lines.get(l - 1)?;
            let mut i = start;
            while i < text.len() {
                if text[i] == '"' {
                    let mut k = 0usize;
                    while text.get(i + 1 + k) == Some(&'#') {
                        k += 1;
                    }
                    if k >= hashes {
                        return Some((l, i + hashes + 2));
                    }
                }
                i += 1;
            }
            l += 1;
            start = 0;
        }
    }

    /// Render a string literal value, preserving the raw
    /// form it was written in when the source at `span`
    /// is exactly that raw literal (Closure69-a: the AST
    /// holds only the decoded value, so the source is
    /// checked character for character; a synthetic or
    /// desugared string falls back to the escaped form).
    /// Annotation arguments and import paths have no
    /// expression span to check and canonicalize to the
    /// escaped form, which is the same value.
    fn str_literal(&self, span: Span, s: &str) -> String {
        if let Some(raw) = self.raw_source_form(span, s) {
            return raw;
        }
        // Reconciliation: a synthetic/desugared value with a
        // newline or quote still prints in raw form so
        // embedded HTML/JSON stays readable and formatting
        // stays idempotent.
        string_literal(s)
    }

    fn raw_source_form(&self, span: Span, s: &str) -> Option<String> {
        let line = self.source_lines.get(span.line.checked_sub(1)?)?;
        let start = span.col.checked_sub(1)?;
        let hashes = raw_string_hashes(line, start)?;
        let candidate = format!("r{}\"{}\"{}", "#".repeat(hashes), s, "#".repeat(hashes));
        // Source text from the span, lines joined with LF
        // (source_lines already dropped each CRLF's CR, and
        // the lexer normalized CRLF in the value to LF, so
        // the two agree). Only as much as the candidate.
        let want = candidate.chars().count();
        let mut src = String::new();
        let mut have = 0usize;
        let mut l = span.line;
        while have < want {
            let text = self.source_lines.get(l - 1)?;
            let from = if l == span.line { start } else { 0 };
            if from > text.len() {
                return None;
            }
            src.extend(&text[from..]);
            have += text.len() - from;
            if have >= want {
                break;
            }
            src.push('\n');
            have += 1;
            l += 1;
        }
        if src.starts_with(&candidate) {
            Some(candidate)
        } else {
            None
        }
    }

    fn source_char(&self, pos: (usize, usize)) -> Option<char> {
        self.source_lines
            .get(pos.0.checked_sub(1)?)
            .and_then(|line| line.get(pos.1.checked_sub(1)?))
            .copied()
    }

    /// The last non-whitespace source character before
    /// `pos`, with its position.
    fn prev_non_ws(&self, pos: (usize, usize)) -> Option<(char, (usize, usize))> {
        let (mut line, mut col) = pos;
        loop {
            if col > 1 {
                col -= 1;
            } else if line > 1 {
                line -= 1;
                col = self.source_lines.get(line - 1).map_or(1, |l| l.len() + 1);
                continue;
            } else {
                return None;
            }
            match self.source_char((line, col)) {
                Some(c) if !c.is_whitespace() => return Some((c, (line, col))),
                Some(_) => {}
                None => {
                    if line == 1 {
                        return None;
                    }
                    line -= 1;
                    col = self.source_lines.get(line - 1).map_or(1, |l| l.len() + 1);
                }
            }
        }
    }

    /// Position of the `)` matching the `(` at `open`,
    /// skipping strings, char literals and comments.
    fn matching_close_paren(&self, open: (usize, usize)) -> Option<(usize, usize)> {
        let mut depth = 0usize;
        let mut line = open.0;
        let mut scanned = 0usize;
        let mut resume_col: Option<usize> = None;
        while let Some(text) = self.source_lines.get(line - 1) {
            let mut col = resume_col
                .take()
                .unwrap_or(if line == open.0 { open.1 } else { 1 });
            while col <= text.len() {
                scanned += 1;
                if scanned > 200_000 {
                    return None;
                }
                let c = text[col - 1];
                let next = text.get(col).copied();
                match c {
                    '"' => {
                        col += 1;
                        while col <= text.len() {
                            match text[col - 1] {
                                '\\' => col += 2,
                                '"' => {
                                    col += 1;
                                    break;
                                }
                                _ => col += 1,
                            }
                        }
                    }
                    // Closure69-a: parentheses inside a raw
                    // literal (possibly multiline) are text.
                    'r' if raw_string_hashes(text, col - 1).is_some() => {
                        match self.skip_raw_source(line, col) {
                            Some((l, c)) if l == line => col = c,
                            Some((l, c)) => {
                                line = l;
                                resume_col = Some(c);
                                break;
                            }
                            None => return None,
                        }
                    }
                    '\'' if text.get(col + 1) == Some(&'\'') => col += 3,
                    '\'' if next == Some('\\') && text.get(col + 2) == Some(&'\'') => col += 4,
                    '/' if next == Some('/') => break,
                    '/' if next == Some('*') => {
                        let mut comment_depth = 0usize;
                        let mut closed = false;
                        while col <= text.len() {
                            if text[col - 1] == '/' && text.get(col) == Some(&'*') {
                                comment_depth += 1;
                                col += 2;
                            } else if text[col - 1] == '*' && text.get(col) == Some(&'/') {
                                comment_depth -= 1;
                                col += 2;
                                if comment_depth == 0 {
                                    closed = true;
                                    break;
                                }
                            } else {
                                col += 1;
                            }
                        }
                        if !closed {
                            // Block comment continues on the
                            // next line; the outer loop's
                            // line advance must not lose it,
                            // so give up rather than guess.
                            return None;
                        }
                    }
                    '(' => {
                        depth += 1;
                        col += 1;
                    }
                    ')' => {
                        depth -= 1;
                        if depth == 0 {
                            return Some((line, col));
                        }
                        col += 1;
                    }
                    _ => col += 1,
                }
            }
            if resume_col.is_none() {
                line += 1;
            }
        }
        None
    }

    /// Whether `e` was written inside dropped parentheses
    /// (closure22 stage 9): its recorded end is a `)` (the
    /// source-preserving parser records the closing paren
    /// of a grouped expression) and the `(` immediately
    /// before its start closes at that end (allowing
    /// nested groups `((x))`, whose inner close sits
    /// before the recorded outer end with only `)`s
    /// between). A call argument's preceding `(` closes
    /// after the argument's own end, so it is not grouped.
    fn grouped_paren(&self, e: &Expr) -> bool {
        if e.span.end_line == 0 || self.source_char(e.span.end_pos()) != Some(')') {
            return false;
        }
        // The character before the expression, skipping
        // whitespace and any comments sitting between the
        // dropped `(` and the expression (`(/* c */ a)`).
        let mut pos = expr_start(e);
        let open = loop {
            let Some((c, at)) = self.prev_non_ws(pos) else {
                return false;
            };
            if let Some(comment) = self.comments.iter().find(|comment| {
                let start = (comment.line, comment.col);
                let last = comment.text.rsplit('\n').next().unwrap_or("");
                let end = if comment.end_line == comment.line {
                    (comment.line, comment.col + comment.text.chars().count())
                } else {
                    (comment.end_line, last.chars().count() + 1)
                };
                start <= at && at < end
            }) {
                pos = (comment.line, comment.col);
                continue;
            }
            if c != '(' {
                return false;
            }
            break at;
        };
        let Some(close) = self.matching_close_paren(open) else {
            return false;
        };
        if close > e.span.end_pos() {
            return false;
        }
        // Between the inner group's close and the recorded
        // end there may only be further closing parens.
        let mut pos = close;
        while pos < e.span.end_pos() {
            pos = if pos.1 > self.source_lines.get(pos.0 - 1).map_or(0, |l| l.len()) {
                (pos.0 + 1, 1)
            } else {
                (pos.0, pos.1 + 1)
            };
            match self.source_char(pos) {
                Some(')') if pos == e.span.end_pos() => return true,
                Some(')') => {}
                Some(c) if c.is_whitespace() => {}
                _ => return false,
            }
        }
        close == e.span.end_pos()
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
    /// Returns the end line of the last comment taken, so
    /// the caller can advance its previous-end tracking
    /// past a multi-line trailing block comment
    /// (closure61-a: without it the blank-line logic
    /// invented a blank line after such a comment on the
    /// second format).
    fn take_trailing(
        &mut self,
        start_line: usize,
        end_line: usize,
        before: (usize, usize),
        indent: usize,
        text: &mut String,
    ) -> Option<usize> {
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
        let last_end = taken.iter().map(|c| c.end_line).max();
        append_trailing(text, &taken, indent);
        last_end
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

    /// Like `take_inline_before`, but a comment directly
    /// after a `(` is left for the grouped sub-expression
    /// it opens (`(/* c */ 1 + 2) * 3`, closure23 round 2:
    /// the outer composite used to claim it and print it
    /// before the parentheses).
    fn take_inline_before_deferring_grouped(
        &mut self,
        pos: (usize, usize),
        indent: usize,
    ) -> String {
        let mut out = String::new();
        while let Some(comment) = self.peek_comment() {
            if (comment.line, comment.col) >= pos
                || matches!(
                    self.prev_non_ws((comment.line, comment.col)),
                    Some(('(', _))
                )
            {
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

    /// Whether only whitespace and comments sit in the
    /// source range `[start, end)`.
    fn code_range_empty(&self, start: (usize, usize), end: (usize, usize)) -> bool {
        let (mut line, mut col) = start;
        while (line, col) < end {
            let Some(chars) = self.source_lines.get(line - 1) else {
                return false;
            };
            if col > chars.len() {
                line += 1;
                col = 1;
                continue;
            }
            let c = chars[col - 1];
            let next = chars.get(col).copied();
            if c.is_whitespace() {
                col += 1;
            } else if c == '/' && next == Some('/') {
                col = chars.len() + 1;
            } else if c == '/' && next == Some('*') {
                let mut comment_depth = 0usize;
                loop {
                    let Some(chars) = self.source_lines.get(line - 1) else {
                        return false;
                    };
                    if col > chars.len() {
                        line += 1;
                        col = 1;
                        if (line, col) >= end {
                            break;
                        }
                        continue;
                    }
                    if chars[col - 1] == '/' && chars.get(col) == Some(&'*') {
                        comment_depth += 1;
                        col += 2;
                    } else if chars[col - 1] == '*' && chars.get(col) == Some(&'/') {
                        comment_depth -= 1;
                        col += 2;
                        if comment_depth == 0 {
                            break;
                        }
                    } else {
                        col += 1;
                    }
                }
            } else {
                return false;
            }
        }
        true
    }

    /// Comments written directly after a token (`a. /* c */
    /// b`, `a?. /* c */ b`, closure23 round 2), as a
    /// leading-space fragment the caller prints between
    /// the token and what follows. Claimed only when
    /// nothing but whitespace/comments sits between the
    /// token and the comment, so a comment after the
    /// following name is never stolen here.
    fn take_after_token(
        &mut self,
        token_pos: (usize, usize),
        token_len: usize,
        indent: usize,
    ) -> String {
        let start = (token_pos.0, token_pos.1 + token_len);
        let mut out = String::new();
        while let Some(comment) = self.peek_comment() {
            let pos = (comment.line, comment.col);
            if pos < start || !self.code_range_empty(start, pos) {
                break;
            }
            let comment = comment.clone();
            self.next_comment += 1;
            if out.is_empty() {
                out.push(' ');
            }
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

    /// Render a qualified / bracketed head (`a::b`,
    /// `Option<`, `m!`, `f::<`) with a comment between
    /// its tokens in its exact slot (closure23 round 2).
    /// The written head tokens must be exactly the
    /// rendered ones; a comment after the head is not
    /// scanned and keeps its own claim.
    fn claim_head_tokens(
        &mut self,
        rendered: &str,
        scan_from: (usize, usize),
        boundary: (usize, usize),
        indent: usize,
    ) -> String {
        let rendered_tokens: Vec<String> = pattern_tokens(rendered)
            .into_iter()
            .map(|(t, _)| t)
            .collect();
        let k = rendered_tokens.len();
        if k < 2 || boundary <= scan_from {
            return rendered.to_string();
        }
        let Some((source_tokens, _, comments)) = self.scan_source_limited(scan_from, boundary, k)
        else {
            return rendered.to_string();
        };
        if source_tokens != rendered_tokens {
            return rendered.to_string();
        }
        let inside: Vec<(usize, (usize, usize))> = comments
            .into_iter()
            .filter(|(slot, _)| *slot > 0 && *slot < k)
            .collect();
        if inside.is_empty() {
            return rendered.to_string();
        }
        self.claim_aligned(rendered.to_string(), &source_tokens, &inside, indent)
            .unwrap_or_else(|| rendered.to_string())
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
        // Closure22: for a grouped expression (`(f(x)
        // /* c */)`) the recorded end is the dropped
        // paren, not this construct's own close; a comment
        // after the own close belongs to the paren (the
        // `expr` wrapper prints it inside the parens), so
        // stop before it instead of pulling it inside the
        // brackets.
        // Closure23 round 2: the recorded end can be the
        // statement `;` (an expression statement's span
        // end overwrites the call's), so claim only a
        // comment whose following code starts with this
        // construct's closing bracket (or a trailing
        // comma before it), or which sits directly
        // before a recorded closing bracket. A comment
        // after the close (`println(1) /* c */;`) is
        // left for the statement tail claim instead of
        // moving inside the brackets.
        let grouped = self.grouped_paren(e);
        let mut inline = String::new();
        while let Some(comment) = self.peek_comment() {
            if (comment.line, comment.col) >= e.span.end_pos() {
                break;
            }
            if grouped
                && matches!(
                    self.prev_non_ws((comment.line, comment.col)),
                    Some((')' | ']' | '}', _))
                )
            {
                break;
            }
            let inside = match self.code_between(comment, e.span.end_pos()) {
                Some(code) => {
                    (code.is_empty()
                        && matches!(self.source_char(e.span.end_pos()), Some(')' | ']' | '}')))
                        || code.starts_with([')', ']', '}'])
                        || (code.starts_with(',') && code[1..].starts_with([')', ']', '}']))
                }
                None => false,
            };
            if !inside {
                break;
            }
            let comment = comment.clone();
            self.next_comment += 1;
            if comment.text.starts_with("//") {
                inline.push_str(&comment.text);
                inline.push('\n');
                inline.push_str(&"    ".repeat(indent + 1));
            } else {
                let pad = "    ".repeat(indent + 1);
                inline.push_str(&render_comment(&comment.text, &pad));
                inline.push(' ');
            }
        }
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
                let mut comment_depth = 0usize;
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
                    if chars[col - 1] == '/' && chars.get(col) == Some(&'*') {
                        comment_depth += 1;
                        col += 2;
                    } else if chars[col - 1] == '*' && chars.get(col) == Some(&'/') {
                        comment_depth -= 1;
                        col += 2;
                        if comment_depth == 0 {
                            break;
                        }
                    } else {
                        col += 1;
                    }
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
    /// and `marker` is the exact code that must appear
    /// between the comment and that boundary for the
    /// comment to belong after the pattern/name: `=>`
    /// for a match arm, `if` for a guarded arm, `=` for
    /// a let-pattern, `:`/`=`/`in` for a binding name
    /// (closure23 stage 9: the claim used to accept any
    /// code merely ending in the marker, so a comment
    /// before the name — `let /* c */ x = 1`,
    /// `{ x: 1, /* c */ y: 2 }` — was stolen to after
    /// the name; interior pattern comments are claimed
    /// by the alignment in `pattern_text_c`, not here).
    /// Returns "" or a leading-space fragment printed
    /// after the rendered pattern/name.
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
                Some(code) => code == marker,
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

    /// A comment after the last sub-expression / sub-type /
    /// header element of a construct, before the punctuation
    /// that closes it (`let x = 1 + 2 /* c */;`,
    /// `if a && b /* c */ {`, `List<Int /* c */>`,
    /// closure21 stage 9): it stays in that exact place
    /// instead of relocating to trailing position after the
    /// `;` or inside the following block. Claimed only when
    /// the comment starts before `boundary` (the closing
    /// punctuation or following construct) and the code
    /// between the comment and `boundary` satisfies `pred`
    /// (usually empty: nothing but the comment sits between
    /// the last element and the punctuation). Returns "" or
    /// a leading-space fragment; a line comment continues
    /// on the next line at `indent`, where the caller then
    /// prints the punctuation.
    fn take_tail_comment(
        &mut self,
        boundary: (usize, usize),
        pred: &dyn Fn(&str) -> bool,
        indent: usize,
    ) -> String {
        let mut out = String::new();
        while let Some(comment) = self.peek_comment() {
            if (comment.line, comment.col) >= boundary {
                break;
            }
            let claim = match self.code_between(comment, boundary) {
                Some(code) => pred(&code),
                None => false,
            };
            if !claim {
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

    /// A comment after the last sub-expression of a
    /// statement/item, before its `;` (`let x = 1 + 2
    /// /* c */;`, closure21 stage 9), inserted before the
    /// rendered `;` instead of trailing after it. `end_pos`
    /// is the statement/item span end, which must be the
    /// `;` itself in the source.
    fn insert_semi_tail(&mut self, text: &mut String, end_pos: (usize, usize), indent: usize) {
        if !text.ends_with(';') {
            return;
        }
        let is_semi = self
            .source_lines
            .get(end_pos.0.wrapping_sub(1))
            .and_then(|line| line.get(end_pos.1.wrapping_sub(1)))
            == Some(&';');
        if !is_semi {
            return;
        }
        let tail = self.take_tail_comment(end_pos, &|code| code.is_empty(), indent);
        if !tail.is_empty() {
            text.insert_str(text.len() - 1, &tail);
        }
    }

    /// Render a pattern with comments inside it in their
    /// exact place (`Some(/* c */ v)`, `Rect(w /* c */, h)`,
    /// `Point { x: /* c */ px, .. }`, `1 /* c */ | 2`,
    /// closure21 stage 9). Patterns carry no spans, so the
    /// placement is reconstructed from the source: the
    /// rendered pattern's token sequence is aligned against
    /// the source tokens starting at `scan_from` (up to the
    /// `marker` token before `boundary`), and each comment
    /// found between source tokens is re-inserted at the
    /// aligned rendered slot. The alignment covers every
    /// canonicalization that changes the token sequence
    /// (closure22/23 stage 9): struct shorthand `x: x` ->
    /// `x` (the field name and colon are deleted, so a
    /// comment before the binding lands before the
    /// shorthand name and one after it lands after), a
    /// re-escaped or re-based literal (`"a\u{9}b"` ->
    /// `"a\tb"`, `0x10` -> `16`: same literal class,
    /// substituted), the inserted comma of a one-element
    /// tuple pattern `(a)` -> `(a,)`, and a dropped
    /// trailing comma (`(a, b /* c */,)` -> `(a, b /* c */)`,
    /// `Point { x, .. /* c */, }`). The alignment is total
    /// (closure23): any remaining token difference aligns
    /// by cheapest edit, so a comment inside the pattern
    /// always lands at its nearest rendered slot, never
    /// after the whole pattern. A comment after the whole
    /// pattern is claimed by `take_pattern_comment`.
    fn pattern_text_c(
        &mut self,
        rendered: String,
        scan_from: (usize, usize),
        boundary: (usize, usize),
        marker: &str,
        indent: usize,
    ) -> String {
        let mut rendered = rendered;
        let aligned = self
            .scan_pattern_source(scan_from, boundary)
            .and_then(|(mut source_tokens, _, comments)| {
                // The scan runs to `boundary`, so the last
                // token is the marker (`=>`, guard `if`, or
                // let `=`) separating pattern from what
                // follows; the pattern is everything before
                // it. Comments at or after that slot sit
                // after the pattern and stay for the
                // after-pattern claim.
                if source_tokens.last().map(String::as_str) != Some(marker) {
                    return None;
                }
                source_tokens.pop();
                let inside: Vec<(usize, (usize, usize))> = comments
                    .into_iter()
                    .filter(|(slot, _)| *slot < source_tokens.len())
                    .collect();
                Some((source_tokens, inside))
            })
            .and_then(|(source_tokens, inside)| {
                rendered = preserve_raw_pattern_tokens(rendered.clone(), &source_tokens);
                self.claim_aligned(rendered.clone(), &source_tokens, &inside, indent)
            });
        let out = aligned.unwrap_or(rendered);
        let comment = self.take_pattern_comment(boundary, marker, indent);
        format!("{out}{comment}")
    }

    /// Align `source_tokens` against the rendered text and
    /// claim the comments at the given source slots from
    /// the head of the comment queue, re-inserting each at
    /// its aligned rendered slot (closure23 stage 9; the
    /// shared mechanism behind pattern, trait-use and
    /// bound comment placement). `None` — claiming
    /// nothing — when the queue head is not exactly those
    /// comments, so a caller whose scan range was wrong
    /// never steals a comment from elsewhere.
    fn claim_aligned(
        &mut self,
        rendered: String,
        source_tokens: &[String],
        comments: &[(usize, (usize, usize))],
        indent: usize,
    ) -> Option<String> {
        if !comments.iter().enumerate().all(|(i, (_, pos))| {
            self.comments
                .get(self.next_comment + i)
                .is_some_and(|c| (c.line, c.col) == *pos)
        }) {
            return None;
        }
        let rendered_names: Vec<String> = pattern_tokens(&rendered)
            .into_iter()
            .map(|(t, _)| t)
            .collect();
        let slot_map = align_tokens(source_tokens, &rendered_names);
        let claimed: Vec<(usize, Comment)> = comments
            .iter()
            .map(|(slot, _)| {
                let comment = self.comments[self.next_comment].clone();
                self.next_comment += 1;
                (slot_map[*slot], comment)
            })
            .collect();
        Some(insert_aligned_comments(rendered, &claimed, indent))
    }

    /// Remove and return the still-pending comments whose
    /// start lies in `[start, end)`, in source order
    /// (closure23 stage 9). A `where` clause canonicalizes
    /// into the type-parameter list, which prints before
    /// the clause's source position (after `implements`,
    /// the parameters and the return type), so its
    /// comments must be lifted out of the queue ahead of
    /// the header comments that precede them in the
    /// source but print after the type parameters.
    fn extract_comments_between(
        &mut self,
        start: (usize, usize),
        end: (usize, usize),
    ) -> Vec<Comment> {
        let mut taken = Vec::new();
        let mut i = self.next_comment;
        while i < self.comments.len() {
            let pos = (self.comments[i].line, self.comments[i].col);
            if pos >= start && pos < end {
                taken.push(self.comments.remove(i));
            } else {
                i += 1;
            }
        }
        taken
    }

    /// Lift comments written between a declaration
    /// keyword and its name (`trait /* c */ Named`,
    /// `let /* c */ x = 1`, `fn /* c */ f()`, closure23
    /// stage 9; they used to relocate inside the body or
    /// before the first member/parameter) out of the
    /// queue, as a fragment printed before the name.
    /// `boundary` is a position after the name.
    fn extract_before_name(
        &mut self,
        start: (usize, usize),
        name: &str,
        boundary: (usize, usize),
        indent: usize,
    ) -> String {
        let Some((tokens, positions, _)) = self.scan_source_limited(start, boundary, 32) else {
            return String::new();
        };
        let Some(idx) = tokens
            .iter()
            .enumerate()
            .skip(1)
            .find(|(_, t)| t.as_str() == name)
            .map(|(i, _)| i)
        else {
            return String::new();
        };
        // Only comments after the token immediately
        // before the name (the declaration keyword):
        // a comment between a modifier and that keyword
        // (`abstract /* c */ class Shape`) belongs to
        // the modifier head, claimed separately
        // (closure23 round 2).
        let extracted = self.extract_comments_between(positions[idx - 1], positions[idx]);
        let mut out = String::new();
        for comment in &extracted {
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

    /// Render a declaration head — modifiers plus the
    /// declaration keyword, or modifiers plus a field
    /// name (`abstract class`, `pub abstract fn`,
    /// `pure inline fn`, `pub lazy cache`) — with a
    /// comment between any two head tokens in its exact
    /// slot (closure23 round 2; it used to print as a
    /// leading comment line, or before the name). The
    /// written head tokens are the rendered ones in some
    /// order (modifiers canonicalize: `inline pure` ->
    /// `pure inline`), so a comment follows the token it
    /// was written after. A comment still pending before
    /// the head sat between an annotation and the
    /// declaration and prints before the head. Claims
    /// nothing when the source head is not exactly the
    /// rendered token multiset, or the queue head is not
    /// exactly these comments. `boundary` is a position
    /// after the head (the name, parameters, or type).
    fn claim_modifier_head(
        &mut self,
        rendered_head: &str,
        scan_from: (usize, usize),
        boundary: (usize, usize),
        indent: usize,
    ) -> String {
        let rendered_tokens: Vec<String> = pattern_tokens(rendered_head)
            .into_iter()
            .map(|(t, _)| t)
            .collect();
        let k = rendered_tokens.len();
        if k == 0 || boundary <= scan_from {
            return rendered_head.to_string();
        }
        let Some((source_tokens, _, comments)) = self.scan_source_limited(scan_from, boundary, k)
        else {
            return rendered_head.to_string();
        };
        if source_tokens.len() != k {
            return rendered_head.to_string();
        }
        let mut sorted_source = source_tokens.clone();
        let mut sorted_rendered = rendered_tokens.clone();
        sorted_source.sort();
        sorted_rendered.sort();
        if sorted_source != sorted_rendered {
            return rendered_head.to_string();
        }
        // Pending comments before the head (between an
        // annotation and the declaration), then the head
        // comments in source order.
        let mut expected: Vec<(usize, (usize, usize))> = Vec::new();
        let mut i = self.next_comment;
        while let Some(comment) = self.comments.get(i) {
            if (comment.line, comment.col) >= scan_from {
                break;
            }
            expected.push((0, (comment.line, comment.col)));
            i += 1;
        }
        for (slot, pos) in comments {
            if slot == 0 || slot >= k {
                continue;
            }
            // The comment follows source token `slot - 1`;
            // print it after that token's rendered place.
            let token = &source_tokens[slot - 1];
            let occurrence = source_tokens[..slot].iter().filter(|t| *t == token).count();
            let rendered_slot = rendered_tokens
                .iter()
                .enumerate()
                .filter(|(_, t)| *t == token)
                .nth(occurrence - 1)
                .map(|(idx, _)| idx + 1)
                .unwrap_or(slot);
            expected.push((rendered_slot, pos));
        }
        if !expected.iter().enumerate().all(|(j, (_, pos))| {
            self.comments
                .get(self.next_comment + j)
                .is_some_and(|c| (c.line, c.col) == *pos)
        }) {
            return rendered_head.to_string();
        }
        let claimed: Vec<(usize, Comment)> = expected
            .into_iter()
            .map(|(slot, _)| {
                let comment = self.comments[self.next_comment].clone();
                self.next_comment += 1;
                (slot, comment)
            })
            .collect();
        insert_aligned_comments(rendered_head.to_string(), &claimed, indent)
    }

    /// Render one annotation with a comment inside it
    /// in its exact slot (`@derive(/* c */ Clone, Eq
    /// /* c */)`, `@ /* c */ derive(Clone)`, closure23
    /// round 2; it used to relocate inside the following
    /// body). A comment pending before the annotation
    /// sat between two annotations and prints before it.
    fn claim_annotation(&mut self, ann: &Annotation, indent: usize) -> String {
        let rendered = annotation_text(ann);
        let rendered_tokens: Vec<String> = pattern_tokens(&rendered)
            .into_iter()
            .map(|(t, _)| t)
            .collect();
        let k = rendered_tokens.len();
        let scan_from = (ann.span.line, ann.span.col);
        let Some((source_tokens, _, comments)) =
            self.scan_source_limited(scan_from, (ann.span.line + 50, 1), k)
        else {
            return rendered;
        };
        if source_tokens.len() != k
            || !source_tokens.iter().zip(&rendered_tokens).all(|(a, b)| {
                a == b
                    || ((a.starts_with('"') || a.starts_with("r\"") || a.starts_with("r#"))
                        && b.starts_with('"'))
            })
        {
            return rendered;
        }
        let mut expected: Vec<(usize, (usize, usize))> = Vec::new();
        let mut i = self.next_comment;
        while let Some(comment) = self.comments.get(i) {
            if (comment.line, comment.col) >= scan_from {
                break;
            }
            expected.push((0, (comment.line, comment.col)));
            i += 1;
        }
        for (slot, pos) in comments {
            if slot < k {
                expected.push((slot, pos));
            }
        }
        if !expected.iter().enumerate().all(|(j, (_, pos))| {
            self.comments
                .get(self.next_comment + j)
                .is_some_and(|c| (c.line, c.col) == *pos)
        }) {
            return rendered;
        }
        let claimed: Vec<(usize, Comment)> = expected
            .into_iter()
            .map(|(slot, _)| {
                let comment = self.comments[self.next_comment].clone();
                self.next_comment += 1;
                (slot, comment)
            })
            .collect();
        insert_aligned_comments(rendered, &claimed, indent)
    }

    /// Render a trait use with comments inside it in
    /// their exact place (`Sized<Int /* c */>`,
    /// `Conv</* c */ Int, String>`, closure23 stage 9;
    /// it used to print after the trait or inside the
    /// following body). `span` is the trait name, and
    /// `boundary` is where the next construct starts; the
    /// use's own token extent is found by angle-bracket
    /// balance, so a comment after the use (before a
    /// comma, `where`, or `{`) prints after it and a
    /// comment beyond that is never claimed here.
    fn trait_use_text_c(
        &mut self,
        name: &str,
        span: Span,
        boundary: (usize, usize),
        indent: usize,
    ) -> String {
        let rendered = trait_use_display(name);
        let start = (span.line, span.col);
        if boundary <= start {
            return rendered;
        }
        let Some((tokens, _, comments)) = self.scan_pattern_source(start, boundary) else {
            return rendered;
        };
        let base = rendered.split('<').next().unwrap_or(&rendered);
        if tokens.first().map(String::as_str) != Some(base) {
            return rendered;
        }
        let use_len = if tokens.get(1).map(String::as_str) == Some("<") {
            let mut depth = 0usize;
            let mut end = None;
            for (i, token) in tokens.iter().enumerate().skip(1) {
                match token.as_str() {
                    "<" => depth += 1,
                    ">" => {
                        depth -= 1;
                        if depth == 0 {
                            end = Some(i + 1);
                            break;
                        }
                    }
                    _ => {}
                }
            }
            match end {
                Some(end) => end,
                None => return rendered,
            }
        } else {
            1
        };
        let inside: Vec<(usize, (usize, usize))> = comments
            .into_iter()
            .filter(|(slot, _)| *slot <= use_len)
            .collect();
        self.claim_aligned(rendered.clone(), &tokens[..use_len], &inside, indent)
            .unwrap_or(rendered)
    }

    /// Lift a header's `where` clause comments out of the
    /// queue (closure23 stage 9), grouped by bound
    /// segment: each segment is one `T: Bound + Bound`
    /// with its source tokens and the comments inside it
    /// at their source slots, ready to align into the
    /// type-parameter list the clause canonicalizes into.
    /// Comments before the first bound parameter (right
    /// after `where`) come back separately as the lead,
    /// keeping their established placement after the
    /// header. `scan_from`/`boundary` delimit the header
    /// (class: declaration to first member; function:
    /// declaration to body or `;`).
    fn extract_where(
        &mut self,
        scan_from: (usize, usize),
        boundary: (usize, usize),
    ) -> (Vec<WhereSegment>, Vec<Comment>) {
        let Some((tokens, positions, comments)) = self.scan_pattern_source(scan_from, boundary)
        else {
            return (Vec::new(), Vec::new());
        };
        // The `where` keyword at bracket depth zero whose
        // following tokens are bound-shaped (`T: ...`); a
        // parameter or field named `where` sits inside
        // brackets or is not followed by that shape.
        let mut depth = 0isize;
        let mut where_idx = None;
        for (i, token) in tokens.iter().enumerate() {
            match token.as_str() {
                "<" | "(" | "[" => depth += 1,
                ">" | ")" | "]" => depth -= 1,
                "where" if depth == 0 && tokens.get(i + 2).map(String::as_str) == Some(":") => {
                    where_idx = Some(i);
                    break;
                }
                _ => {}
            }
        }
        let Some(where_idx) = where_idx else {
            return (Vec::new(), Vec::new());
        };
        // The clause ends at the body brace, the abstract
        // `;`, or a contract clause, at depth zero.
        let mut depth = 0isize;
        let mut stop_idx = tokens.len();
        for (i, token) in tokens.iter().enumerate().skip(where_idx + 1) {
            match token.as_str() {
                "<" | "(" | "[" => depth += 1,
                ">" | ")" | "]" => depth -= 1,
                "{" | ";" | "requires" | "ensures" if depth == 0 => {
                    stop_idx = i;
                    break;
                }
                _ => {}
            }
        }
        // Split into bound segments at top-level commas.
        let mut ranges: Vec<(usize, usize)> = Vec::new();
        let mut depth = 0isize;
        let mut seg_start = where_idx + 1;
        for (i, token) in tokens.iter().enumerate().take(stop_idx).skip(where_idx + 1) {
            match token.as_str() {
                "<" | "(" | "[" => depth += 1,
                ">" | ")" | "]" => depth -= 1,
                "," if depth == 0 => {
                    ranges.push((seg_start, i));
                    seg_start = i + 1;
                }
                _ => {}
            }
        }
        if seg_start < stop_idx {
            ranges.push((seg_start, stop_idx));
        }
        if ranges.is_empty()
            || ranges
                .iter()
                .any(|(a, b)| b - a < 3 || tokens[a + 1] != ":")
        {
            return (Vec::new(), Vec::new());
        }
        let end_pos = positions.get(stop_idx).copied().unwrap_or(boundary);
        let extracted = self.extract_comments_between(positions[where_idx], end_pos);
        // Match extracted comments back to their scan slots.
        let mut by_pos: Vec<((usize, usize), Comment)> = extracted
            .into_iter()
            .map(|c| ((c.line, c.col), c))
            .collect();
        let mut segments: Vec<WhereSegment> = ranges
            .iter()
            .map(|(a, b)| WhereSegment {
                param: tokens[*a].clone(),
                tokens: tokens[*a..*b].to_vec(),
                comments: Vec::new(),
            })
            .collect();
        let mut lead = Vec::new();
        for (slot, pos) in comments {
            if slot <= where_idx || slot > stop_idx {
                continue;
            }
            let Some(at) = by_pos.iter().position(|(p, _)| *p == pos) else {
                continue;
            };
            let (_, comment) = by_pos.remove(at);
            if slot == where_idx + 1 {
                lead.push(comment);
                continue;
            }
            // The segment this slot belongs to: the last
            // segment starting at or before it (a comment
            // right after a comma has the next segment's
            // start as its slot).
            let seg = ranges.iter().rposition(|(a, _)| *a <= slot).unwrap_or(0);
            let seg_slot = slot - ranges[seg].0;
            segments[seg].comments.push((seg_slot, comment));
        }
        (segments, lead)
    }

    /// Render a type-parameter list with comments inside
    /// it — and inside any `where` bound that
    /// canonicalizes into it — in their exact place
    /// (`fn f<T: /* c */ Named, U /* c */>(...)`,
    /// `class Box<T> where T: Sized<Int /* c */>>` ->
    /// `class Box<T: Sized<Int /* c */>>`, closure23
    /// stage 9; interior comments used to collect before
    /// the closing `>` or relocate into the body).
    /// `scan_from`/`boundary` delimit the header holding
    /// the written list. Returns "" for no parameters.
    fn type_params_text_c(
        &mut self,
        params: &[(String, Option<String>)],
        scan_from: (usize, usize),
        boundary: (usize, usize),
        where_segments: &[WhereSegment],
        indent: usize,
    ) -> String {
        if params.is_empty() {
            return String::new();
        }
        let rendered: Vec<String> = params
            .iter()
            .map(|(n, b)| match b {
                Some(bound) => format!("{n}: {}", trait_use_display(bound)),
                None => n.clone(),
            })
            .collect();
        // The written list: the first `<...>` in the
        // header, split into per-parameter segments.
        let inline =
            self.scan_pattern_source(scan_from, boundary)
                .and_then(|(tokens, _, comments)| {
                    let open = tokens.iter().position(|t| t == "<")?;
                    let mut depth = 0isize;
                    let mut close = None;
                    for (i, token) in tokens.iter().enumerate().skip(open) {
                        match token.as_str() {
                            "<" => depth += 1,
                            ">" => {
                                depth -= 1;
                                if depth == 0 {
                                    close = Some(i);
                                    break;
                                }
                            }
                            _ => {}
                        }
                    }
                    let close = close?;
                    let mut ranges: Vec<(usize, usize)> = Vec::new();
                    let mut depth = 0isize;
                    let mut seg_start = open + 1;
                    for (i, token) in tokens.iter().enumerate().take(close).skip(open + 1) {
                        match token.as_str() {
                            "<" | "(" | "[" => depth += 1,
                            ">" | ")" | "]" => depth -= 1,
                            "," if depth == 0 => {
                                ranges.push((seg_start, i));
                                seg_start = i + 1;
                            }
                            _ => {}
                        }
                    }
                    if seg_start < close {
                        ranges.push((seg_start, close));
                    }
                    if ranges.len() != params.len() {
                        return None;
                    }
                    let segments: Vec<(Vec<String>, Vec<(usize, (usize, usize))>)> = ranges
                        .iter()
                        .enumerate()
                        .map(|(index, (a, b))| {
                            let seg_comments = comments
                                .iter()
                                .filter(|(slot, _)| {
                                    // A comment after the last
                                    // segment, before `>`, belongs
                                    // to that segment's tail.
                                    (*slot >= *a && *slot <= *b)
                                        || (index + 1 == ranges.len() && *slot == close)
                                })
                                .map(|(slot, pos)| (slot - a, *pos))
                                .collect();
                            (tokens[*a..*b].to_vec(), seg_comments)
                        })
                        .collect();
                    Some(segments)
                });
        // Inline comments claim from the queue head, in
        // source order across segments; if the head is not
        // exactly them, claim none of them here.
        let inline_claimable = inline.as_ref().is_some_and(|segments| {
            let positions: Vec<(usize, usize)> = segments
                .iter()
                .flat_map(|(_, cs)| cs.iter().map(|(_, pos)| *pos))
                .collect();
            positions.iter().enumerate().all(|(i, pos)| {
                self.comments
                    .get(self.next_comment + i)
                    .is_some_and(|c| (c.line, c.col) == *pos)
            })
        });
        let mut parts: Vec<String> = Vec::new();
        for (index, (name, _)) in params.iter().enumerate() {
            let segment = &rendered[index];
            let rendered_names: Vec<String> = pattern_tokens(segment)
                .into_iter()
                .map(|(t, _)| t)
                .collect();
            let mut claimed: Vec<(usize, Comment)> = Vec::new();
            if inline_claimable {
                if let Some(segments) = &inline {
                    let (source_tokens, seg_comments) = &segments[index];
                    let slot_map = align_tokens(source_tokens, &rendered_names);
                    for (slot, _) in seg_comments {
                        let comment = self.comments[self.next_comment].clone();
                        self.next_comment += 1;
                        claimed.push((slot_map[*slot], comment));
                    }
                }
            }
            for where_seg in where_segments.iter().filter(|s| s.param == *name) {
                let slot_map = align_tokens(&where_seg.tokens, &rendered_names);
                for (slot, comment) in &where_seg.comments {
                    claimed.push((slot_map[*slot], comment.clone()));
                }
            }
            parts.push(insert_aligned_comments(segment.clone(), &claimed, indent));
        }
        format!("<{}>", parts.join(", "))
    }

    /// Render a simple type-parameter list (struct, enum,
    /// trait, actor) with interior comments in place.
    fn simple_type_params_text_c(
        &mut self,
        params: &[String],
        scan_from: (usize, usize),
        boundary: (usize, usize),
        indent: usize,
    ) -> String {
        let params: Vec<(String, Option<String>)> = params
            .iter()
            .map(|p| match p.split_once(": ") {
                // A preserving parse stores a written trait
                // bound as `T: Bound` (closure23).
                Some((name, bound)) => (name.to_string(), Some(bound.replace(" + ", "+"))),
                None => (p.clone(), None),
            })
            .collect();
        self.type_params_text_c(&params, scan_from, boundary, &[], indent)
    }

    /// Scan every source token from `scan_from` to
    /// `boundary`, collecting the comments found between
    /// them, each with the slot (number of tokens before
    /// it) it sat in, and each token's start position.
    /// `None` when a token cannot be scanned. The caller
    /// strips any trailing marker token and decides which
    /// comment slots are inside the construct (closure22:
    /// the source may hold more tokens than the rendered
    /// form, e.g. shorthand; closure23: the same scan
    /// serves trait uses, type-parameter lists and
    /// `where` clauses).
    #[allow(clippy::type_complexity)]
    fn scan_pattern_source(
        &self,
        scan_from: (usize, usize),
        boundary: (usize, usize),
    ) -> Option<(
        Vec<String>,
        Vec<(usize, usize)>,
        Vec<(usize, (usize, usize))>,
    )> {
        self.scan_source_limited(scan_from, boundary, usize::MAX)
    }

    fn scan_source_limited(
        &self,
        scan_from: (usize, usize),
        boundary: (usize, usize),
        limit: usize,
    ) -> Option<(
        Vec<String>,
        Vec<(usize, usize)>,
        Vec<(usize, (usize, usize))>,
    )> {
        // Flatten the source from scan_from to boundary
        // into (char, line, col) so tokenizing is linear.
        let mut chars: Vec<(char, usize, usize)> = Vec::new();
        let mut line = scan_from.0;
        while line <= boundary.0 && line >= 1 {
            let Some(text) = self.source_lines.get(line - 1) else {
                break;
            };
            let start_col = if line == scan_from.0 { scan_from.1 } else { 1 };
            for (i, c) in text.iter().enumerate() {
                let col = i + 1;
                if col < start_col {
                    continue;
                }
                if (line, col) >= boundary {
                    break;
                }
                chars.push((*c, line, col));
            }
            if (line, usize::MAX) >= boundary {
                break;
            }
            chars.push(('\n', line, text.len() + 1));
            line += 1;
            if chars.len() > 4_000_000 {
                return None;
            }
        }
        let mut tokens: Vec<String> = Vec::new();
        let mut positions: Vec<(usize, usize)> = Vec::new();
        let mut comments: Vec<(usize, (usize, usize))> = Vec::new();
        let mut i = 0;
        while tokens.len() <= 1_000_000 && tokens.len() < limit {
            // Skip whitespace and comments.
            loop {
                while i < chars.len() && chars[i].0.is_whitespace() {
                    i += 1;
                }
                if i + 1 < chars.len() && chars[i].0 == '/' && chars[i + 1].0 == '/' {
                    comments.push((tokens.len(), (chars[i].1, chars[i].2)));
                    while i < chars.len() && chars[i].0 != '\n' {
                        i += 1;
                    }
                    continue;
                }
                if i + 1 < chars.len() && chars[i].0 == '/' && chars[i + 1].0 == '*' {
                    comments.push((tokens.len(), (chars[i].1, chars[i].2)));
                    let mut comment_depth = 0usize;
                    let mut closed = false;
                    while i + 1 < chars.len() {
                        if chars[i].0 == '/' && chars[i + 1].0 == '*' {
                            comment_depth += 1;
                            i += 2;
                        } else if chars[i].0 == '*' && chars[i + 1].0 == '/' {
                            comment_depth -= 1;
                            i += 2;
                            if comment_depth == 0 {
                                closed = true;
                                break;
                            }
                        } else {
                            i += 1;
                        }
                    }
                    if !closed {
                        return None;
                    }
                    continue;
                }
                break;
            }
            if i >= chars.len() {
                break;
            }
            let (token, next) = scan_pattern_token(&chars, i)?;
            positions.push((chars[i].1, chars[i].2));
            tokens.push(token);
            i = next;
        }
        if tokens.len() > 1_000_000 {
            return None;
        }
        Some((tokens, positions, comments))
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
            if (comment.line, comment.col) >= boundary
                || matches!(
                    self.prev_non_ws((comment.line, comment.col)),
                    Some((',', _))
                )
            {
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
                            || (code.is_empty() && self.source_char(boundary) == Some('}'))
                    } else {
                        code.starts_with(',')
                            || code.starts_with('}')
                            || (code.is_empty() && self.source_char(boundary) == Some('}'))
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

    /// A comment after a member, before its comma or
    /// the container's closing brace (`x: Int /* c */}`,
    /// closure23 round 2: the last member's comment used
    /// to print after the inserted comma). An empty code
    /// range claims only when the boundary is the brace
    /// itself, so a comment after a comma, before the
    /// next member, is not stolen here.
    fn take_member_tail(&mut self, boundary: (usize, usize), indent: usize) -> String {
        // A comment after the comma belongs after it
        // (leading inside the container), not before it.
        if self.peek_comment().is_some_and(|comment| {
            matches!(
                self.prev_non_ws((comment.line, comment.col)),
                Some((',', _))
            )
        }) {
            return String::new();
        }
        let before_brace = self.source_char(boundary) == Some('}');
        self.take_tail_comment(
            boundary,
            &|code| {
                code.starts_with(',') || code.starts_with('}') || (before_brace && code.is_empty())
            },
            indent,
        )
    }

    /// Whether a `}` code token sits in `[start, end)`,
    /// skipping strings and comments.
    fn code_contains_close(&self, start: (usize, usize), end: (usize, usize)) -> bool {
        let (mut line, mut col) = start;
        while (line, col) < end {
            let Some(chars) = self.source_lines.get(line - 1) else {
                return false;
            };
            if col > chars.len() {
                line += 1;
                col = 1;
                continue;
            }
            let c = chars[col - 1];
            let next = chars.get(col).copied();
            match c {
                '}' => return true,
                // Closure69-a: a `}` inside a raw literal
                // is text, not the closing brace.
                'r' if raw_string_hashes(chars, col - 1).is_some() => {
                    match self.skip_raw_source(line, col) {
                        Some((l, c)) => {
                            line = l;
                            col = c;
                        }
                        None => return false,
                    }
                }
                '"' => {
                    col += 1;
                    while col <= chars.len() {
                        match chars[col - 1] {
                            '\\' => col += 2,
                            '"' => {
                                col += 1;
                                break;
                            }
                            _ => col += 1,
                        }
                    }
                }
                '/' if next == Some('/') => col = chars.len() + 1,
                '/' if next == Some('*') => {
                    let mut comment_depth = 0usize;
                    loop {
                        let Some(chars) = self.source_lines.get(line - 1) else {
                            return false;
                        };
                        if col > chars.len() {
                            line += 1;
                            col = 1;
                            if (line, col) >= end {
                                break;
                            }
                            continue;
                        }
                        if chars[col - 1] == '/' && chars.get(col) == Some(&'*') {
                            comment_depth += 1;
                            col += 2;
                        } else if chars[col - 1] == '*' && chars.get(col) == Some(&'/') {
                            comment_depth -= 1;
                            col += 2;
                            if comment_depth == 0 {
                                break;
                            }
                        } else {
                            col += 1;
                        }
                    }
                }
                _ => col += 1,
            }
        }
        false
    }

    /// Position of a match/select's own closing brace:
    /// the first `}` token after the last arm's end, or
    /// `end` itself when that is the brace.
    fn own_close_pos(&self, last_arm_end: (usize, usize), end: (usize, usize)) -> (usize, usize) {
        let start = (last_arm_end.0, last_arm_end.1 + 1);
        if start < end {
            if let Some((tokens, positions, _)) = self.scan_source_limited(start, end, 16) {
                for (token, pos) in tokens.iter().zip(&positions) {
                    if token == "}" {
                        return *pos;
                    }
                }
            }
        }
        end
    }

    /// Leading comments inside a match/select, before its
    /// own closing brace. The recorded span end can be
    /// the statement `;`, so a comment after the closing
    /// brace (`match x { ... } /* c */;`, closure23
    /// round 2) must not be claimed inside: it stays for
    /// the statement tail. `last_arm_end` is the last
    /// arm's recorded end; the first `}` after it is the
    /// construct's own close.
    fn take_leading_inside_close(
        &mut self,
        last_arm_end: (usize, usize),
        end: (usize, usize),
        indent: usize,
        out: &mut String,
        prev_end: Option<usize>,
    ) {
        let scan_from = (last_arm_end.0, last_arm_end.1 + 1);
        let mut prev = prev_end;
        while let Some(comment) = self.peek_comment() {
            let pos = (comment.line, comment.col);
            if pos >= end || self.code_contains_close(scan_from, pos) {
                break;
            }
            let last = self.take_leading((pos.0, pos.1 + 1), indent, out, prev);
            prev = last.or(prev);
        }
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

    /// Comma-joined sub-types, in source order: a comment
    /// before an element's comma stays with that element
    /// (`Result<Int /* c */, String>`), and a comment after
    /// the last element stays inside the brackets
    /// (`List<Int /* c */>`, closure21 stage 9; it used to
    /// relocate before the value that followed the type).
    /// `end_pos` is the enclosing type's closing bracket.
    fn ty_seq(&mut self, tys: &[TypeExpr], end_pos: (usize, usize), indent: usize) -> Vec<String> {
        self.ty_seq_tail(tys, end_pos, &|code| code.is_empty(), indent)
    }

    /// `ty_seq` with a caller-chosen last-element tail
    /// predicate (a generic call's type arguments end at
    /// a `>` that is not the recorded end, closure23
    /// round 2).
    fn ty_seq_tail(
        &mut self,
        tys: &[TypeExpr],
        end_pos: (usize, usize),
        tail_pred: &dyn Fn(&str) -> bool,
        indent: usize,
    ) -> Vec<String> {
        let mut parts: Vec<String> = Vec::new();
        for (index, t) in tys.iter().enumerate() {
            let mut part = self.ty_c(t, indent);
            if let Some(next) = tys.get(index + 1) {
                let next_span = ty_span(next);
                part.push_str(
                    &self.take_before_comma_comment((next_span.line, next_span.col), indent),
                );
            } else {
                part.push_str(&self.take_tail_comment(end_pos, tail_pred, indent));
            }
            parts.push(part);
        }
        parts
    }

    /// Render a type, keeping comments inside it in place
    /// (`List</* c */ Int>`, `x: /* c */ Int`; closure13
    /// stage 9, tails closure21). Each sub-type claims the
    /// pending comments before its own span, in source
    /// order, exactly as sub-expressions do. The free `ty`
    /// remains the comment-free rendering for
    /// non-formatter callers.
    fn ty_c(&mut self, t: &TypeExpr, indent: usize) -> String {
        let span = ty_span(t);
        let prefix = self.take_inline_before((span.line, span.col), indent);
        let end_pos = span.end_pos();
        let body = match t {
            TypeExpr::Named(n, _) => {
                // Closure23 round 2: `a /* c */ :: B` in a
                // qualified type name keeps its slot.
                self.claim_head_tokens(n, (span.line, span.col), (span.line + 50, 1), indent)
            }
            TypeExpr::Option(inner, _) => {
                // Closure23 round 2: `Option /* c */ <Int>`
                // keeps its slot instead of moving inside
                // the angle brackets.
                let head = self.claim_head_tokens(
                    "Option<",
                    (span.line, span.col),
                    (ty_span(inner).line, ty_span(inner).col),
                    indent,
                );
                let parts = self.ty_seq(std::slice::from_ref(inner.as_ref()), end_pos, indent);
                format!("{head}{}>", parts[0])
            }
            TypeExpr::Result(a, b, _) => {
                let head = self.claim_head_tokens(
                    "Result<",
                    (span.line, span.col),
                    (ty_span(a).line, ty_span(a).col),
                    indent,
                );
                let parts = self.ty_seq(&[(**a).clone(), (**b).clone()], end_pos, indent);
                format!("{head}{}, {}>", parts[0], parts[1])
            }
            TypeExpr::List(inner, _) => {
                let head = self.claim_head_tokens(
                    "List<",
                    (span.line, span.col),
                    (ty_span(inner).line, ty_span(inner).col),
                    indent,
                );
                let parts = self.ty_seq(std::slice::from_ref(inner.as_ref()), end_pos, indent);
                format!("{head}{}>", parts[0])
            }
            TypeExpr::Tuple(ts, _) => {
                if ts.is_empty() {
                    let tail = self.take_tail_comment(end_pos, &|code| code.is_empty(), indent);
                    format!("({tail})")
                } else {
                    let parts = self.ty_seq(ts, end_pos, indent);
                    if parts.len() == 1 {
                        format!("({},)", parts[0])
                    } else {
                        format!("({})", parts.join(", "))
                    }
                }
            }
            TypeExpr::Generic(n, args, _) if n == "$dyn" => {
                // Closure23: `dyn /* c */ Sized<Int /* c */>`
                // keeps both comments in place, aligned
                // against the source tokens up to the trait
                // use's end (the type span ends at its last
                // token).
                let rendered = dyn_display(args);
                let boundary = if span.end_line == 0 {
                    None
                } else if rendered.contains('<') {
                    Some((span.end_line, span.end_col + 1))
                } else {
                    let name_len = rendered
                        .strip_prefix("dyn ")
                        .map(|n| n.chars().count())
                        .unwrap_or(0);
                    Some((span.end_line, span.end_col + name_len))
                };
                match boundary
                    .and_then(|boundary| self.scan_pattern_source((span.line, span.col), boundary))
                {
                    Some((tokens, _, comments)) => self
                        .claim_aligned(rendered.clone(), &tokens, &comments, indent)
                        .unwrap_or(rendered),
                    None => rendered,
                }
            }
            TypeExpr::Generic(n, args, _) if n == "Array" && args.len() == 2 => {
                let head = self.claim_head_tokens(
                    "Array<",
                    (span.line, span.col),
                    (ty_span(&args[0]).line, ty_span(&args[0]).col),
                    indent,
                );
                let elem = self.ty_c(&args[0], indent);
                // `Array<Int /* c */, 3>`, `Array<Int, /* c */ 3>`,
                // `Array<Int, 3 /* c */>`: the length is a
                // synthetic type with no span of its own, so
                // claim by the code up to the closing `>`.
                let before_comma =
                    self.take_tail_comment(end_pos, &|code| code.starts_with(','), indent);
                let before_len = self.take_tail_comment(
                    end_pos,
                    &|code| !code.is_empty() && code.chars().all(|c| c.is_ascii_digit()),
                    indent,
                );
                let len = self.ty_c(&args[1], indent);
                let tail = self.take_tail_comment(end_pos, &|code| code.is_empty(), indent);
                format!(
                    "{head}{elem}{before_comma},{before_len} {}{tail}>",
                    len.strip_prefix("$const").unwrap_or(&len)
                )
            }
            TypeExpr::Generic(n, args, _) if n == "$assoc" || n == "$assoc_owner" => {
                // `T /* c */ :: Out` and `T:: /* c */ Out`:
                // both sides carry the head's span, so claim
                // by the code up to the associated name.
                let a = self.ty_c(&args[0], indent);
                let before =
                    self.take_tail_comment(end_pos, &|code| code.starts_with("::"), indent);
                let after = self.take_tail_comment(end_pos, &|code| code.is_empty(), indent);
                let b = self.ty_c(&args[1], indent);
                let head = format!("{a}{before}::{after} {b}")
                    .replace(":: ", "::")
                    .replace("::/*", ":: /*");
                if args.len() > 2 {
                    // Closure23: `alias::Box<Int>`;
                    // closure23 round 2: `Box /* c */ <Int>`.
                    let angle = self.take_decl_comment(
                        (ty_span(&args[2]).line, ty_span(&args[2]).col),
                        &["<"],
                        indent,
                    );
                    let parts = self.ty_seq(&args[2..], end_pos, indent);
                    format!("{head}{angle}<{}>", parts.join(", "))
                } else {
                    head
                }
            }
            TypeExpr::Generic(n, args, _) if n == "$pure_fn" => {
                format!("pure {}", self.ty_c(&args[0], indent))
            }
            TypeExpr::Generic(n, args, _) if n == "$async_fn" => {
                // Closure23 round 2: `async /* c */ fn(...)`.
                let inner_span = ty_span(&args[0]);
                let comment = self.take_tail_comment(
                    (inner_span.line, inner_span.col),
                    &|code| code == "fn",
                    indent,
                );
                format!("async{comment} {}", self.ty_c(&args[0], indent))
            }
            TypeExpr::Generic(n, args, _) => {
                let boundary = args
                    .first()
                    .map(|t| (ty_span(t).line, ty_span(t).col))
                    .unwrap_or(end_pos);
                let head = self.claim_head_tokens(
                    &format!("{n}<"),
                    (span.line, span.col),
                    boundary,
                    indent,
                );
                let parts = self.ty_seq(args, end_pos, indent);
                format!("{head}{}>", parts.join(", "))
            }
            TypeExpr::Fn(params, ret, _) => {
                // Closure23 round 2: `fn /* c */ (Int)`.
                let boundary = params
                    .first()
                    .map(|t| (ty_span(t).line, ty_span(t).col))
                    .unwrap_or((ty_span(ret).line, ty_span(ret).col));
                let head = self.claim_head_tokens("fn(", (span.line, span.col), boundary, indent);
                let parts = self.ty_seq(params, end_pos, indent);
                let close = self.take_param_close_comment(
                    (ty_span(ret).line, ty_span(ret).col),
                    ')',
                    indent,
                );
                // `fn(Int) /* c */ -> Int` stays before the
                // arrow instead of relocating after it.
                let arrow = self.take_tail_comment(
                    (ty_span(ret).line, ty_span(ret).col),
                    &|code| code == "->",
                    indent,
                );
                let ret = self.ty_c(ret, indent);
                format!("{head}{}{}){arrow} -> {}", parts.join(", "), close, ret)
            }
            TypeExpr::Ref(mutable, inner, _) => {
                // Closure23 round 2: `& /* c */ mut Int`
                // keeps its slot instead of moving after
                // `mut`.
                let head = if *mutable {
                    self.claim_modifier_head(
                        "& mut",
                        (span.line, span.col),
                        (ty_span(inner).line, ty_span(inner).col),
                        indent,
                    )
                } else {
                    "&".to_string()
                };
                let inner = self.ty_c(inner, indent);
                // `& /* c */ Int` keeps a space before the
                // comment the inner type claimed as prefix.
                let gap = if inner.starts_with('/') && !*mutable {
                    " "
                } else {
                    ""
                };
                if *mutable {
                    format!("{head} {inner}")
                } else {
                    format!("{head}{gap}{inner}")
                }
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

/// `dyn Trait` display including associated-type
/// bindings (`dyn Iter<Item = Int>`, closure29-d).
fn dyn_display(args: &[TypeExpr]) -> String {
    let base = trait_use_display(&ty(&args[0]));
    let binds: Vec<String> = args[1..]
        .iter()
        .filter_map(|a| match a {
            TypeExpr::Generic(n, bargs, _) if n == "$assoc_bind" && bargs.len() == 2 => {
                Some(format!("{} = {}", ty(&bargs[0]), ty(&bargs[1])))
            }
            _ => None,
        })
        .collect();
    if binds.is_empty() {
        format!("dyn {base}")
    } else if let Some(stripped) = base.strip_suffix('>') {
        format!("dyn {stripped}, {}>", binds.join(", "))
    } else {
        format!("dyn {base}<{}>", binds.join(", "))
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
        TypeExpr::Generic(n, args, _) if n == "$dyn" => dyn_display(args),
        TypeExpr::Generic(n, args, _) if n == "Array" && args.len() == 2 => {
            let len = ty(&args[1]);
            format!(
                "Array<{}, {}>",
                ty(&args[0]),
                len.strip_prefix("$const").unwrap_or(&len)
            )
        }
        TypeExpr::Generic(n, args, _) if n == "$assoc" || n == "$assoc_owner" => {
            // Closure23: `alias::Box<Int>` carries its
            // type arguments after owner/member.
            if args.len() > 2 {
                format!(
                    "{}::{}<{}>",
                    ty(&args[0]),
                    ty(&args[1]),
                    args[2..].iter().map(ty).collect::<Vec<_>>().join(", ")
                )
            } else {
                format!("{}::{}", ty(&args[0]), ty(&args[1]))
            }
        }
        TypeExpr::Generic(n, args, _) if n == "$pure_fn" => {
            format!("pure {}", ty(&args[0]))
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

/// Print a string value as a literal. Values containing a
/// newline or a quote use the raw form `r#"..."#` (with as
/// many '#' as the value needs) so embedded HTML/JSON stays
/// readable and formatting stays idempotent: the raw form
/// lexes back to the same value and prints the same way.
/// Values with other control characters keep escapes.
fn string_literal(s: &str) -> String {
    let raw_ok = (s.contains('\n') || s.contains('"'))
        && s.chars()
            .all(|c| c == '\n' || c == '\t' || ((c as u32) >= 0x20 && (c as u32) != 0x7f));
    if !raw_ok {
        return format!("\"{}\"", escape(s));
    }
    let mut hashes = 1usize;
    while s.contains(&format!("\"{}", "#".repeat(hashes))) {
        hashes += 1;
    }
    let marks = "#".repeat(hashes);
    format!("r{marks}\"{s}\"{marks}")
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
        // Closure50-a: UInt128 bound value is a bit pattern.
        Some(crate::ast::NumSuffix::U128) => {
            format!("{}u128", b.value as u128)
        }
        Some(sfx) => format!("{}{}", b.value, sfx.text()),
        None => b.value.to_string(),
    }
}

/// Align source tokens against rendered tokens
/// (closure22/23 stage 9), returning for every source
/// slot (0..=source.len()) the rendered slot a comment in
/// that source slot belongs in. The alignment is total:
/// exact matches and same-literal-class substitutions
/// (a re-escaped or re-based literal) are cheapest, then
/// deletion of an identifier, `:` or `,` (struct
/// shorthand `x: x` -> `x`, a dropped trailing comma)
/// and insertion of punctuation (the comma of
/// `(a)` -> `(a,)`), then any other deletion, insertion
/// or substitution — so a canonicalization that renames
/// or drops a token still maps a comment to its nearest
/// rendered slot instead of falling back to after the
/// whole construct. Ties prefer deletion, so shorthand
/// aligns to the binding copy and a comment before the
/// binding lands before the shorthand name. A comment
/// in a slot before an inserted token stays before it;
/// a comment after the last source token lands after
/// the last rendered token.
fn align_tokens(source: &[String], rendered: &[String]) -> Vec<usize> {
    fn literal_class(token: &str) -> Option<char> {
        let first = token.chars().next()?;
        match first {
            '"' => Some('"'),
            // Closure69-a: a raw literal aligns with the
            // plain string it may render as, and vice versa.
            'r' if token.starts_with("r\"") || token.starts_with("r#") => Some('"'),
            '\'' => Some('\''),
            c if c.is_ascii_digit() => Some('0'),
            _ => None,
        }
    }
    fn is_word(token: &str) -> bool {
        token
            .chars()
            .next()
            .is_some_and(|c| c.is_alphanumeric() || c == '_')
    }
    fn delete_cost(token: &str) -> u32 {
        if token == ":" || token == "," || is_word(token) {
            10
        } else {
            12
        }
    }
    fn insert_cost(token: &str) -> u32 {
        if is_word(token) || literal_class(token).is_some() {
            12
        } else {
            10
        }
    }
    fn subst_cost(a: &str, b: &str) -> Option<u32> {
        if a == b {
            Some(0)
        } else if literal_class(a).is_some() && literal_class(a) == literal_class(b) {
            Some(1)
        } else {
            Some(15)
        }
    }
    let (n, m) = (source.len(), rendered.len());
    // The quadratic table is capped; a pathological
    // construct (a pattern with thousands of tokens)
    // aligns greedily instead of not at all.
    if (n + 1).saturating_mul(m + 1) > 4_000_000 {
        return align_tokens_greedy(source, rendered);
    }
    // Edit-distance DP from the end, flat table.
    let stride = m + 1;
    let mut cost = vec![0u32; (n + 1) * stride];
    for i in (0..=n).rev() {
        for j in (0..=m).rev() {
            if i == n && j == m {
                continue;
            }
            let mut best = u32::MAX / 4;
            if i < n && j < m {
                if let Some(c) = subst_cost(&source[i], &rendered[j]) {
                    best = best.min(cost[(i + 1) * stride + j + 1].saturating_add(c));
                }
            }
            if i < n {
                best = best.min(cost[(i + 1) * stride + j].saturating_add(delete_cost(&source[i])));
            }
            if j < m {
                best = best.min(cost[i * stride + j + 1].saturating_add(insert_cost(&rendered[j])));
            }
            cost[i * stride + j] = best;
        }
    }
    // Walk the alignment, recording each source slot's
    // rendered slot before consuming the op at that slot
    // (so a comment stays before an inserted token).
    let mut slot_map = vec![usize::MAX; n + 1];
    let (mut i, mut j) = (0usize, 0usize);
    loop {
        if slot_map[i] == usize::MAX {
            slot_map[i] = j;
        }
        if i == n && j == m {
            break;
        }
        let here = cost[i * stride + j];
        if i < n && cost[(i + 1) * stride + j].saturating_add(delete_cost(&source[i])) == here {
            // Prefer deletion on a tie (shorthand), but
            // never delete past an exact match that is
            // strictly cheaper.
            let match_cost = if i < n && j < m && source[i] == rendered[j] {
                Some(cost[(i + 1) * stride + j + 1])
            } else {
                None
            };
            if match_cost.is_none_or(|c| c >= here) {
                i += 1;
                continue;
            }
        }
        if i < n
            && j < m
            && subst_cost(&source[i], &rendered[j])
                .is_some_and(|c| cost[(i + 1) * stride + j + 1].saturating_add(c) == here)
        {
            i += 1;
            j += 1;
        } else if j < m
            && cost[i * stride + j + 1].saturating_add(insert_cost(&rendered[j])) == here
        {
            j += 1;
        } else if i < n {
            i += 1;
        } else {
            j += 1;
        }
    }
    slot_map[n] = m;
    slot_map
}

/// Greedy alignment for constructs too large for the
/// quadratic table (closure23 stage 9): exact and
/// literal-class matches, shorthand and trailing-comma
/// deletion, and lookahead insertion/deletion, so even
/// a pattern with thousands of tokens keeps its comments
/// at their exact slots.
fn align_tokens_greedy(source: &[String], rendered: &[String]) -> Vec<usize> {
    fn literal_class(token: &str) -> Option<char> {
        let first = token.chars().next()?;
        match first {
            '"' => Some('"'),
            // Closure69-a: a raw literal aligns with the
            // plain string it may render as, and vice versa.
            'r' if token.starts_with("r\"") || token.starts_with("r#") => Some('"'),
            '\'' => Some('\''),
            c if c.is_ascii_digit() => Some('0'),
            _ => None,
        }
    }
    let (n, m) = (source.len(), rendered.len());
    let mut slot_map = vec![usize::MAX; n + 1];
    let (mut i, mut j) = (0usize, 0usize);
    while i < n || j < m {
        if i <= n && slot_map[i] == usize::MAX {
            slot_map[i] = j;
        }
        if i < n
            && j < m
            && (source[i] == rendered[j]
                || (literal_class(&source[i]).is_some()
                    && literal_class(&source[i]) == literal_class(&rendered[j])))
        {
            i += 1;
            j += 1;
        } else if i + 2 < n
            && j < m
            && source[i + 1] == ":"
            && source[i] == rendered[j]
            && source[i + 2] == rendered[j]
        {
            // Struct shorthand: delete field name + colon.
            slot_map[i + 1] = j;
            slot_map[i + 2] = j;
            i += 2;
        } else if i < n
            && source[i] == ","
            && source.get(i + 1).is_some_and(|t| t == ")" || t == "}")
        {
            i += 1;
        } else if j < m
            && (i >= n || !source[i..(i + 3).min(n)].contains(&rendered[j]))
            && (i >= n || rendered[j..(j + 3).min(m)].contains(&source[i]))
        {
            j += 1;
        } else if i < n && (j >= m || !rendered[j..(j + 3).min(m)].contains(&source[i])) {
            i += 1;
        } else if i < n && j < m {
            i += 1;
            j += 1;
        } else if i < n {
            i += 1;
        } else {
            j += 1;
        }
    }
    for slot in slot_map.iter_mut() {
        if *slot == usize::MAX {
            *slot = m;
        }
    }
    slot_map[n] = m;
    slot_map
}

/// Insert comments at rendered token slots into rendered
/// text (closure23 stage 9), spacing each so it reads as
/// written: a space before it unless the previous token
/// opens a bracket, a space after it unless the next
/// token is closing punctuation, and a line comment
/// continues the construct on the next line.
fn insert_aligned_comments(
    rendered: String,
    claimed: &[(usize, Comment)],
    indent: usize,
) -> String {
    if claimed.is_empty() {
        return rendered;
    }
    let rendered_tokens = pattern_tokens(&rendered);
    let mut out = rendered;
    let mut slots: Vec<usize> = claimed.iter().map(|(slot, _)| *slot).collect();
    slots.sort_unstable();
    slots.dedup();
    // Insert from the last slot backwards so byte offsets
    // of earlier tokens stay valid.
    for slot in slots.into_iter().rev() {
        let group: Vec<&Comment> = claimed
            .iter()
            .filter(|(s, _)| *s == slot)
            .map(|(_, c)| c)
            .collect();
        let offset = rendered_tokens
            .get(slot)
            .map(|(_, at)| *at)
            .unwrap_or(out.len());
        let prev = if slot == 0 {
            None
        } else {
            Some(rendered_tokens[slot - 1].0.as_str())
        };
        let next = rendered_tokens
            .get(slot)
            .map(|(t, _)| t.as_str())
            .unwrap_or("");
        let mut fragment = String::new();
        for comment in group {
            let needs_space = (fragment.is_empty()
                && prev.is_some_and(|p| !matches!(p, "(" | "{" | "[" | "<"))
                && !out[..offset].ends_with(' '))
                || fragment.ends_with("*/");
            if needs_space {
                fragment.push(' ');
            }
            if comment.text.starts_with("//") {
                fragment.push_str(&comment.text);
                fragment.push('\n');
                fragment.push_str(&"    ".repeat(indent + 1));
            } else {
                let pad = "    ".repeat(indent + 1);
                fragment.push_str(&render_comment(&comment.text, &pad));
                if !matches!(next, "" | "," | ")" | "]" | ">" | ":" | ";" | "." | "(") {
                    fragment.push(' ');
                }
            }
        }
        out.insert_str(offset, &fragment);
    }
    out
}

/// Tokenize a rendered pattern into (token, byte offset)
/// pairs, with the same token rules the source scan uses,
/// so the two sequences can be matched token for token
/// (closure21 stage 9).
fn pattern_tokens(rendered: &str) -> Vec<(String, usize)> {
    let chars: Vec<(char, usize, usize)> = rendered
        .char_indices()
        .map(|(byte, c)| (c, 1, byte))
        .collect();
    let mut tokens = Vec::new();
    let mut i = 0;
    while i < chars.len() {
        if chars[i].0.is_whitespace() {
            i += 1;
            continue;
        }
        let offset = chars[i].2;
        match scan_pattern_token(&chars, i) {
            Some((token, next)) => {
                tokens.push((token, offset));
                i = next;
            }
            None => break,
        }
    }
    tokens
}

/// One pattern token at `chars[i]`: identifier/keyword,
/// number (a `.` joins only before a digit, so `1..=9`
/// is `1`, `..=`, `9`), string or char literal as written,
/// `..=`/`..`/`::`, or a single punctuation character.
/// The third tuple element is ignored here (byte offset
/// for rendered text, column for source).
fn scan_pattern_token(chars: &[(char, usize, usize)], i: usize) -> Option<(String, usize)> {
    let c = chars.get(i)?.0;
    let peek = |j: usize| chars.get(j).map(|(c, _, _)| *c);
    // Closure69-a: a raw literal is one pattern token,
    // exactly as written (it may span lines in source;
    // the flattened chars carry the newline).
    if c == 'r' && matches!(peek(i + 1), Some('"') | Some('#')) {
        let plain: Vec<char> = chars[i..].iter().map(|(c, _, _)| *c).collect();
        if raw_string_hashes(&plain, 0).is_some() {
            let end = raw_string_end(&plain, 0)?;
            return Some((
                chars[i..i + end].iter().map(|(c, _, _)| c).collect(),
                i + end,
            ));
        }
    }
    if c.is_alphanumeric() || c == '_' {
        let mut j = i;
        while peek(j).is_some_and(|c| c.is_alphanumeric() || c == '_') {
            j += 1;
        }
        // A float literal pattern (`1.5`): the dot joins
        // only when a digit follows it.
        if c.is_ascii_digit()
            && peek(j) == Some('.')
            && peek(j + 1).is_some_and(|c| c.is_ascii_digit())
        {
            j += 1;
            while peek(j).is_some_and(|c| c.is_alphanumeric() || c == '_') {
                j += 1;
            }
        }
        return Some((chars[i..j].iter().map(|(c, _, _)| c).collect(), j));
    }
    if c == '"' || c == '\'' {
        let mut j = i + 1;
        while let Some(ch) = peek(j) {
            if ch == '\\' {
                j += 2;
                continue;
            }
            j += 1;
            if ch == c {
                return Some((chars[i..j].iter().map(|(c, _, _)| c).collect(), j));
            }
            if ch == '\n' {
                return None;
            }
        }
        return None;
    }
    for multi in ["..=", "..", "::", "=>", "->"] {
        let len = multi.chars().count();
        if (0..len).all(|k| peek(i + k) == multi.chars().nth(k)) {
            return Some((multi.to_string(), i + len));
        }
    }
    Some((c.to_string(), i + 1))
}

/// Decode a plain `"..."` token (the formatter's escaped
/// rendering of a string value), or `None` if malformed.
fn decode_plain_string_token(token: &str) -> Option<String> {
    let chars: Vec<char> = token.chars().collect();
    if chars.first() != Some(&'"') || chars.last() != Some(&'"') {
        return None;
    }
    let mut out = String::new();
    let mut i = 1usize;
    while i + 1 < chars.len() {
        if chars[i] == '\\' {
            i += 1;
            match chars.get(i) {
                Some('"') => out.push('"'),
                Some('\\') => out.push('\\'),
                Some('n') => out.push('\n'),
                Some('t') => out.push('\t'),
                Some('r') => out.push('\r'),
                Some('0') => out.push('\0'),
                Some('u') => {
                    if chars.get(i + 1) != Some(&'{') {
                        return None;
                    }
                    let mut j = i + 2;
                    let mut value: u32 = 0;
                    while chars.get(j) != Some(&'}') {
                        value = value
                            .checked_mul(16)?
                            .checked_add(chars.get(j)?.to_digit(16)?)?;
                        j += 1;
                    }
                    out.push(char::from_u32(value)?);
                    i = j;
                }
                _ => return None,
            }
            i += 1;
        } else {
            out.push(chars[i]);
            i += 1;
        }
    }
    Some(out)
}

/// Closure69-a: preserve raw literals in a rendered
/// pattern. Patterns carry no span, so when the source
/// tokens align one-to-one with the rendered tokens and
/// each differing pair is a raw literal rendering as the
/// plain string of the same value, splice the raw form
/// back in. Anything else renders as before.
fn preserve_raw_pattern_tokens(rendered: String, source_tokens: &[String]) -> String {
    let rendered_tokens = pattern_tokens(&rendered);
    if rendered_tokens.len() != source_tokens.len() {
        return rendered;
    }
    let mut out = String::new();
    let mut last = 0usize;
    for ((rtok, offset), stok) in rendered_tokens.iter().zip(source_tokens) {
        if rtok == stok {
            continue;
        }
        let plain: Vec<char> = stok.chars().collect();
        let Some(hashes) = raw_string_hashes(&plain, 0) else {
            return rendered;
        };
        if raw_string_end(&plain, 0) != Some(plain.len()) {
            return rendered;
        }
        let content: String = plain[1 + hashes + 1..plain.len() - 1 - hashes]
            .iter()
            .collect();
        let content = content.replace("\r\n", "\n");
        if decode_plain_string_token(rtok).as_deref() != Some(content.as_str()) {
            return rendered;
        }
        out.push_str(&rendered[last..*offset]);
        out.push_str(stok);
        last = offset + rtok.len();
    }
    out.push_str(&rendered[last..]);
    out
}

fn pattern(p: &Pattern) -> String {
    match p {
        Pattern::Wildcard => "_".into(),
        Pattern::Binding(n) => n.clone(),
        Pattern::Literal(LitPat::Int(n)) => n.to_string(),
        Pattern::Literal(LitPat::Num(v)) => v.render(),
        Pattern::Literal(LitPat::Bool(b)) => b.to_string(),
        Pattern::Literal(LitPat::Str(s)) => string_literal(s),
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
        Pattern::Variant(head, subs) => {
            if subs.is_empty() {
                head.clone()
            } else {
                format!(
                    "{head}({})",
                    subs.iter().map(pattern).collect::<Vec<_>>().join(", ")
                )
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

/// Binary precedence. Postfix receivers and unary
/// operands print at precedence 10, one above `*`/`/`/`%`
/// (9): printing them at 9 dropped the parentheses of
/// `(a * b).abs()` and `-(a * b)`, reformatting to
/// `a * b.abs()` / `-a * b` — a different program
/// (closure54-a).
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
            out.push_str(&self.claim_annotation(ann, indent));
            out.push('\n');
        }
    }

    fn format_item(&mut self, item: &Item, indent: usize) -> String {
        // Closure23: a comment between the declaration
        // keyword and the name (`struct /* c */ Point`)
        // stays there instead of relocating inside the
        // body. Functions handle their own in `fn_decl`;
        // impl headers align as a whole.
        let (name, span) = match item {
            Item::Struct(s) => (Some(s.name.as_str()), s.span),
            Item::Enum(e) => (Some(e.name.as_str()), e.span),
            Item::Const(c) => (Some(c.name.as_str()), c.span),
            Item::Trait(t) => (Some(t.name.as_str()), t.span),
            Item::TypeAlias(a) => (Some(a.name.as_str()), a.span),
            Item::Macro(m) => (Some(m.name.as_str()), m.span),
            Item::Actor(a) => (Some(a.name.as_str()), a.span),
            Item::Class(c) => (Some(c.name.as_str()), c.span),
            _ => (None, item_span(item)),
        };
        let lead = match name {
            Some(name) => {
                self.extract_before_name((span.line, span.col), name, (span.line + 64, 1), indent)
            }
            None => String::new(),
        };
        let mut text = self.format_item_inner(item, indent);
        if !lead.is_empty() {
            if let Some(name) = name {
                let mut inserted = false;
                for kw in [
                    "struct",
                    "enum",
                    "trait",
                    "interface",
                    "class",
                    "actor",
                    "const",
                    "type",
                    "macro",
                ] {
                    let needle = format!("{kw} {name}");
                    if let Some(at) = text.find(&needle) {
                        text.insert_str(at + kw.len() + 1, &lead);
                        inserted = true;
                        break;
                    }
                }
                if !inserted {
                    text = format!("{lead}{text}");
                }
            }
        }
        text
    }

    fn format_item_inner(&mut self, item: &Item, indent: usize) -> String {
        let pad = "    ".repeat(indent);
        match item {
            Item::Import(path, span, kind, cfg) => {
                let mut out = match kind {
                    ImportKind::Reexport => format!("pub import \"{}\"", escape(path)),
                    ImportKind::All => format!("import \"{}\"", escape(path)),
                    ImportKind::Alias(a) => format!("import \"{}\" as {a}", escape(path)),
                    ImportKind::ReexportAlias(a) => {
                        format!("pub import \"{}\" as {a}", escape(path))
                    }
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
                    ImportKind::ReexportNames(names) => format!(
                        "pub import \"{}\" {{{}}}",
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
                // Closure23: comments inside the import
                // (`import /* c */ "path"`, inside a names
                // list) keep their exact slot instead of
                // relocating after the `;`.
                let start = (span.line, span.col);
                if let Some((tokens, _, comments)) =
                    self.scan_source_limited(start, (span.line + 50, 1), 256)
                {
                    if let Some(semi) = tokens.iter().position(|t| t == ";") {
                        let inside: Vec<(usize, (usize, usize))> = comments
                            .into_iter()
                            .filter(|(slot, _)| *slot <= semi)
                            .collect();
                        if !inside.is_empty() {
                            if let Some(aligned) =
                                self.claim_aligned(out.clone(), &tokens[..=semi], &inside, indent)
                            {
                                out = aligned;
                            }
                        }
                    }
                }
                out
            }
            Item::Const(c) => {
                let mut out = String::new();
                self.annotations(&c.annotations, indent, &mut out);
                out.push_str(&pad);
                // Closure23 round 2: a comment between an
                // annotation and `const` prints before it.
                let head = self.claim_modifier_head(
                    "const",
                    (c.span.line, c.span.col),
                    (ty_span(&c.ty).line, ty_span(&c.ty).col),
                    indent,
                );
                // Closure19: `const X /* c */: Int`
                // keeps the comment with the name.
                let name_comment = self.take_pattern_comment(
                    (ty_span(&c.ty).line, ty_span(&c.ty).col),
                    ":",
                    indent,
                );
                let const_ty = self.ty_c(&c.ty, indent);
                let after_ty =
                    self.take_tail_comment(expr_start(&c.value), &|code| code == "=", indent);
                let value = self.expr_indent(&c.value, indent);
                out.push_str(&format!(
                    "{head} {}{}: {}{} = {};",
                    c.name, name_comment, const_ty, after_ty, value
                ));
                out[pad.len()..].to_string()
            }
            Item::TypeAlias(a) => {
                // Closure23 round 2: `@deprecated(...)`
                // on a type alias formats as written (it
                // used to be dropped), and a comment
                // between it and `type` prints before it.
                let mut out = String::new();
                self.annotations(&a.annotations, indent, &mut out);
                out.push_str(&pad);
                let head = self.claim_modifier_head(
                    "type",
                    (a.span.line, a.span.col),
                    (ty_span(&a.ty).line, ty_span(&a.ty).col),
                    indent,
                );
                // Closure20: `type X /* c */ = Int`.
                let comment = self.take_pattern_comment(
                    (ty_span(&a.ty).line, ty_span(&a.ty).col),
                    "=",
                    indent,
                );
                // Closure63-a: generic alias parameters
                // (`type Box<T: Clone> = List<T>;`)
                // render with interior comments in
                // place, like a struct's.
                let tp = self.type_params_text_c(
                    &a.type_params,
                    (a.span.line, a.span.col),
                    (ty_span(&a.ty).line, ty_span(&a.ty).col),
                    &[],
                    indent,
                );
                let alias_ty = self.ty_c(&a.ty, indent);
                let after_ty =
                    self.take_tail_comment(a.span.end_pos(), &|code| code.is_empty(), indent);
                out.push_str(&format!(
                    "{head} {}{tp}{} = {}{};",
                    a.name, comment, alias_ty, after_ty
                ));
                out[pad.len()..].to_string()
            }
            Item::Macro(m) => {
                // Closure20: `macro m /* c */ (x) => ...`;
                // closure23 round 2: a comment inside the
                // parameter list (`macro m(/* c */ x)`,
                // `macro m(x /* c */)`) and one before the
                // arrow (`macro m(x) /* c */ => ...`) keep
                // their exact slots instead of relocating
                // before the body. Parameters carry no
                // spans, so the whole head aligns against
                // the source tokens up to the body.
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
                let head = format!("macro {}({}) =>", m.name, params.join(", "));
                let head = self.claim_head_tokens(
                    &head,
                    (m.span.line, m.span.col),
                    expr_start(&m.body),
                    indent,
                );
                let body = self.expr_indent(&m.body, indent);
                format!("{head} {body};")
            }
            Item::Struct(s) => {
                let mut out = String::new();
                self.annotations(&s.annotations, indent, &mut out);
                out.push_str(&pad);
                let mut members = String::new();
                let mut prev_end = None;
                enum SMember<'a> {
                    Field(&'a (String, TypeExpr, Span)),
                    Special(&'a (bool, String, TypeExpr, Expr, Span)),
                }
                let mut smembers: Vec<(usize, usize, SMember)> = Vec::new();
                for f in &s.fields {
                    // An annotated field starts at its
                    // annotation (closure23 round 2: its
                    // interior comments were claimed as
                    // leading comments of the field).
                    let start = s
                        .member_annotations
                        .iter()
                        .find(|(n, _)| n == &f.0)
                        .and_then(|(_, anns)| anns.first())
                        .map(|a| (a.span.line, a.span.col))
                        .unwrap_or((f.2.line, f.2.col));
                    smembers.push((start.0, start.1, SMember::Field(f)));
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
                // Closure23 round 2: a comment between an
                // annotation and `struct` prints before it.
                let head = self.claim_modifier_head(
                    "struct",
                    (s.span.line, s.span.col),
                    header_boundary,
                    indent,
                );
                let name_comment = if s.type_params.is_empty() {
                    String::new()
                } else {
                    self.take_decl_comment(header_boundary, &["<"], indent)
                };
                let tp = self.simple_type_params_text_c(
                    &s.type_params,
                    (s.span.line, s.span.col),
                    header_boundary,
                    indent,
                );
                let header_comment = self.take_decl_comment(header_boundary, &["{"], indent);
                for (member_start_line, member_start_col, member) in smembers {
                    let span = match &member {
                        SMember::Field((_, _, span)) => *span,
                        SMember::Special((_, _, _, _, span)) => *span,
                    };
                    // Leading comments first: building the line
                    // first let a special field's initializer
                    // claim them as intra-expression comments.
                    let last = self.take_leading(
                        (member_start_line, member_start_col),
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
                            // Closure23 round 2: a comment
                            // between a field annotation and
                            // the name prints before it.
                            let head = self.claim_modifier_head(
                                name,
                                (span.line, span.col),
                                (ty_span(t).line, ty_span(t).col),
                                indent + 1,
                            );
                            // Closure19: `x /* c */: Int`
                            // keeps the comment with the
                            // field name (closure18 did
                            // let/for bindings).
                            let comment = self.take_pattern_comment(
                                (ty_span(t).line, ty_span(t).col),
                                ":",
                                indent + 1,
                            );
                            let t = self.ty_c(t, indent + 1);
                            let boundary =
                                next_member_start(&starts, (span.line, span.col), s.span.end_pos());
                            let after_ty = self.take_member_tail(boundary, indent + 1);
                            format!("{}    {head}{comment}: {t}{after_ty},", pad)
                        }
                        SMember::Special((is_lazy, name, t, init, _)) => {
                            // Closure23 round 2: `lazy /* c */
                            // value` keeps its exact slot.
                            let head = self.claim_modifier_head(
                                &format!("{}{name}", if *is_lazy { "lazy " } else { "static " }),
                                (span.line, span.col),
                                (ty_span(t).line, ty_span(t).col),
                                indent + 1,
                            );
                            let comment = self.take_pattern_comment(
                                (ty_span(t).line, ty_span(t).col),
                                ":",
                                indent + 1,
                            );
                            let t = self.ty_c(t, indent + 1);
                            let after_ty = self.take_tail_comment(
                                expr_start(init),
                                &|code| code == "=",
                                indent + 1,
                            );
                            let init = self.expr(init, 0, indent + 1);
                            let boundary =
                                next_member_start(&starts, (span.line, span.col), s.span.end_pos());
                            let tail = self.take_member_tail(boundary, indent + 1);
                            format!("{}    {head}{comment}: {t}{after_ty} = {init}{tail},", pad,)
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
                        "{head} {}{name_comment}{tp}{header_comment} {{}}",
                        s.name
                    ));
                } else {
                    out.push_str(&format!(
                        "{head} {}{name_comment}{tp}{header_comment} {{\n{members}{pad}}}",
                        s.name
                    ));
                }
                out[pad.len()..].to_string()
            }
            Item::Enum(e) => {
                let mut out = String::new();
                self.annotations(&e.annotations, indent, &mut out);
                out.push_str(&pad);
                let mut members = String::new();
                let mut prev_end = None;
                let starts: Vec<(usize, usize)> = e
                    .variants
                    .iter()
                    .map(|(name, _, span)| {
                        e.member_annotations
                            .iter()
                            .find(|(n, _)| n == name)
                            .and_then(|(_, anns)| anns.first())
                            .map(|a| (a.span.line, a.span.col))
                            .unwrap_or((span.line, span.col))
                    })
                    .collect();
                // Closure20: header comments stay with
                // the enum name / type parameters.
                let header_boundary = starts.first().copied().unwrap_or_else(|| e.span.end_pos());
                let head = self.claim_modifier_head(
                    "enum",
                    (e.span.line, e.span.col),
                    header_boundary,
                    indent,
                );
                let name_comment = if e.type_params.is_empty() {
                    String::new()
                } else {
                    self.take_decl_comment(header_boundary, &["<"], indent)
                };
                let tp = self.simple_type_params_text_c(
                    &e.type_params,
                    (e.span.line, e.span.col),
                    header_boundary,
                    indent,
                );
                let header_comment = self.take_decl_comment(header_boundary, &["{"], indent);
                for (name, payload, span) in &e.variants {
                    let anns = e
                        .member_annotations
                        .iter()
                        .find(|(n, _)| n == name)
                        .map(|(_, anns)| anns.clone());
                    let effective_start = anns
                        .as_ref()
                        .and_then(|a| a.first())
                        .map(|a| (a.span.line, a.span.col))
                        .unwrap_or((span.line, span.col));
                    let last =
                        self.take_leading(effective_start, indent + 1, &mut members, prev_end);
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
                    // Closure23 round 2: a comment between
                    // a variant annotation and the variant
                    // prints before it.
                    let vhead =
                        self.claim_modifier_head(name, (span.line, span.col), boundary, indent + 1);
                    let mut line = if payload.is_empty() {
                        let comment = self.take_variant_comment(boundary, false, indent + 1);
                        format!("{pad}    {vhead}{comment},")
                    } else {
                        // Closure23 round 2: `Circle /* c */
                        // (Int)` keeps its slot instead of
                        // moving inside the payload.
                        let paren = self.take_decl_comment(
                            (ty_span(&payload[0]).line, ty_span(&payload[0]).col),
                            &["("],
                            indent + 1,
                        );
                        let parts = self.ty_seq(payload, span.end_pos(), indent + 1);
                        let comment = self.take_variant_comment(boundary, true, indent + 1);
                        format!("{pad}    {vhead}{paren}({}){comment},", parts.join(", "))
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
                        "{head} {}{name_comment}{tp}{header_comment} {{}}",
                        e.name
                    ));
                } else {
                    out.push_str(&format!(
                        "{head} {}{name_comment}{tp}{header_comment} {{\n{members}{pad}}}",
                        e.name
                    ));
                }
                out[pad.len()..].to_string()
            }
            Item::Trait(t) => {
                // Closure23 round 2: `@deprecated(...)`
                // on a trait formats as written (it used
                // to be dropped).
                let mut ann_out = String::new();
                self.annotations(&t.annotations, indent, &mut ann_out);
                let mut members = String::new();
                let mut prev_end = None;
                let starts: Vec<(usize, usize)> = t
                    .assoc_types
                    .iter()
                    .map(|(_, _, span)| (span.line, span.col))
                    .chain(t.methods.iter().map(|m| {
                        m.annotations
                            .first()
                            .map(|a| (a.span.line, a.span.col))
                            .unwrap_or((m.span.line, m.span.col))
                    }))
                    .collect();
                // Closure20: header comments stay with
                // the trait name / type parameters.
                let header_boundary = starts
                    .iter()
                    .min()
                    .copied()
                    .unwrap_or_else(|| t.span.end_pos());
                let head = self.claim_modifier_head(
                    if t.is_interface { "interface" } else { "trait" },
                    (t.span.line, t.span.col),
                    header_boundary,
                    indent,
                );
                let name_comment = if t.type_params.is_empty() {
                    String::new()
                } else {
                    self.take_decl_comment(header_boundary, &["<"], indent)
                };
                let tp = self.simple_type_params_text_c(
                    &t.type_params,
                    (t.span.line, t.span.col),
                    header_boundary,
                    indent,
                );
                let header_comment = self.take_decl_comment(header_boundary, &["{"], indent);
                // Closure29-d: supertraits as written
                // (`trait B: A + Conv<Int, Out = String>`).
                let supers = if t.supertraits.is_empty() {
                    String::new()
                } else {
                    let parts: Vec<String> = t
                        .supertraits
                        .iter()
                        .map(|sup| {
                            let mut inner: Vec<String> = sup.args.iter().map(ty).collect();
                            inner.extend(
                                sup.assoc
                                    .iter()
                                    .map(|(n, aty, _)| format!("{n} = {}", ty(aty))),
                            );
                            if inner.is_empty() {
                                sup.name.clone()
                            } else {
                                format!("{}<{}>", sup.name, inner.join(", "))
                            }
                        })
                        .collect();
                    format!(": {}", parts.join(" + "))
                };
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
                    let start = m
                        .annotations
                        .first()
                        .map(|a| (a.span.line, a.span.col))
                        .unwrap_or((m.span.line, m.span.col));
                    tmembers.push((start.0, start.1, TMember::Method(m)));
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
                            // Closure23 round 2: `type /* c */
                            // X` keeps its exact slot.
                            let head = self.claim_modifier_head(
                                &format!("type {aname}"),
                                (aspan.line, aspan.col),
                                next_member_start(
                                    &starts,
                                    (aspan.line, aspan.col),
                                    t.span.end_pos(),
                                ),
                                indent + 1,
                            );
                            // Closure20: `type X /* c */ = T;`
                            // and `type X /* c */;`.
                            let mut line = match default {
                                Some(d) => {
                                    let comment = self.take_pattern_comment(
                                        (ty_span(d).line, ty_span(d).col),
                                        "=",
                                        indent + 1,
                                    );
                                    let d = self.ty_c(d, indent + 1);
                                    let after_ty = self.take_tail_comment(
                                        aspan.end_pos(),
                                        &|code| code.is_empty(),
                                        indent + 1,
                                    );
                                    format!("{pad}    {head}{comment} = {d}{after_ty};")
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
                                    format!("{pad}    {head}{comment};")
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
                            let mstart = m
                                .annotations
                                .first()
                                .map(|a| (a.span.line, a.span.col))
                                .unwrap_or((m.span.line, m.span.col));
                            let last =
                                self.take_leading(mstart, indent + 1, &mut members, prev_end);
                            Self::blank_before(&mut members, prev_end, last, mstart.0);
                            // Closure28-c: trait-method
                            // annotations as written.
                            let mut mann_out = String::new();
                            self.annotations(&m.annotations, indent + 1, &mut mann_out);
                            members.push_str(&mann_out);
                            // Closure20: `fn m /* c */ (a: Int)`.
                            let name_boundary = m
                                .params
                                .first()
                                .map(|(_, _, span)| (span.line, span.col))
                                .unwrap_or((ty_span(&m.ret).line, ty_span(&m.ret).col));
                            // Closure23 round 2: `async
                            // /* c */ fn` keeps its slot.
                            let mhead = self.claim_modifier_head(
                                match (m.is_pure, m.async_postfix || !m.is_async) {
                                    (true, true) => "pure fn",
                                    (true, false) => "pure async fn",
                                    (false, true) => "fn",
                                    (false, false) => "async fn",
                                },
                                (m.span.line, m.span.col),
                                name_boundary,
                                indent + 1,
                            );
                            let lead = self.extract_before_name(
                                (m.span.line, m.span.col),
                                &m.name,
                                name_boundary,
                                indent + 1,
                            );
                            // Closure29-d: generic trait
                            // method parameters.
                            let mtp = self.type_params_text_c(
                                &m.type_params,
                                (m.span.line, m.span.col),
                                name_boundary,
                                &[],
                                indent + 1,
                            );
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
                            let arrow = self.take_tail_comment(
                                (ty_span(&m.ret).line, ty_span(&m.ret).col),
                                &|code| code == "->" || code == "async->",
                                indent + 1,
                            );
                            let ret = self.ty_c(&m.ret, indent + 1);
                            let mut line = if m.async_postfix {
                                format!(
                                    "{pad}    {mhead} {lead}{}{mtp}{name_comment}({params}){arrow} async -> {}",
                                    m.name, ret
                                )
                            } else {
                                format!(
                                    "{pad}    {mhead} {lead}{}{mtp}{name_comment}({}){arrow} -> {}",
                                    m.name, params, ret
                                )
                            };
                            line.push_str(&self.clauses(&m.requires, &m.ensures, indent + 1));
                            // Closure55-a: a default method
                            // prints its body; a required
                            // method keeps the `;`.
                            match &m.body {
                                Some(body) => {
                                    line.push(' ');
                                    line.push_str(&self.block(body, indent + 1));
                                }
                                None => {
                                    let tail = self.take_tail_comment(
                                        m.span.end_pos(),
                                        &|code| code.is_empty(),
                                        indent + 1,
                                    );
                                    line.push_str(&tail);
                                    line.push(';');
                                }
                            }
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
                if members.is_empty() {
                    format!(
                        "{ann_out}{head} {}{name_comment}{tp}{supers}{header_comment} {{}}",
                        t.name
                    )
                } else {
                    format!(
                        "{ann_out}{head} {}{name_comment}{tp}{supers}{header_comment} {{\n{members}{pad}}}",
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
                // Closure23: every header slot keeps its
                // comment (`impl /* c */ Sized<Int /* c */>
                // /* c */ for /* c */ Box /* c */ {`, and
                // the extension/companion forms), aligned
                // against the source header tokens.
                let header_boundary = starts.first().copied().unwrap_or_else(|| im.span.end_pos());
                let header = self
                    .scan_pattern_source((im.span.line, im.span.col), header_boundary)
                    .and_then(|(tokens, _, comments)| {
                        let end = tokens.iter().position(|t| t == "{").unwrap_or(tokens.len());
                        let inside: Vec<(usize, (usize, usize))> = comments
                            .into_iter()
                            .filter(|(slot, _)| *slot <= end)
                            .collect();
                        self.claim_aligned(header.clone(), &tokens[..end], &inside, indent)
                    })
                    .unwrap_or(header);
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
                            // Closure23 round 2: `type /* c */
                            // Item` keeps its exact slot.
                            let head = self.claim_modifier_head(
                                &format!("type {name}"),
                                (span.line, span.col),
                                (ty_span(t).line, ty_span(t).col),
                                indent + 1,
                            );
                            let comment = self.take_pattern_comment(
                                (ty_span(t).line, ty_span(t).col),
                                "=",
                                indent + 1,
                            );
                            let assoc_ty = self.ty_c(t, indent + 1);
                            let after_ty = self.take_tail_comment(
                                next_member_start(
                                    &starts,
                                    (span.line, span.col),
                                    im.span.end_pos(),
                                ),
                                &|code| code.starts_with(';'),
                                indent + 1,
                            );
                            let mut line =
                                format!("{pad}    {head}{comment} = {assoc_ty}{after_ty};");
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
                            // Closure23 round 2: `static
                            // /* c */ made` keeps its slot.
                            let head = self.claim_modifier_head(
                                &format!("static {name}"),
                                (span.line, span.col),
                                (ty_span(t).line, ty_span(t).col),
                                indent + 1,
                            );
                            let comment = self.take_pattern_comment(
                                (ty_span(t).line, ty_span(t).col),
                                ":",
                                indent + 1,
                            );
                            let t = self.ty_c(t, indent + 1);
                            // Closure23 round 2: `static made:
                            // Int /* c */ = 0` keeps its slot.
                            let after_ty = self.take_tail_comment(
                                expr_start(init),
                                &|code| code == "=",
                                indent + 1,
                            );
                            let init = self.expr(init, 0, indent + 1);
                            let mut line =
                                format!("{pad}    {head}{comment}: {}{after_ty} = {};", t, init);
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
                let tp = self.simple_type_params_text_c(
                    &a.type_params,
                    (a.span.line, a.span.col),
                    header_boundary,
                    indent,
                );
                let header_comment = self.take_decl_comment(header_boundary, &["{"], indent);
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
                            let t = self.ty_c(t, indent + 1);
                            let boundary =
                                next_member_start(&starts, (span.line, span.col), a.span.end_pos());
                            let after_ty = self.take_member_tail(boundary, indent + 1);
                            let mut line = format!("{pad}    {name}{comment}: {t}{after_ty},");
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
                out.push_str(&self.fn_decl(f, "", indent, false));
                out[pad.len()..].to_string()
            }
        }
    }

    fn format_class(&mut self, c: &ClassDecl, indent: usize) -> String {
        let pad = "    ".repeat(indent);
        let mut out = String::new();
        self.annotations(&c.annotations, indent, &mut out);
        out.push_str(&pad);
        // Closure20: header comments stay with the
        // class name / type parameters / header end.
        // Closure22: the type-parameter claim is bounded
        // by the parent (or first implemented trait), so
        // it also works when the parent takes type
        // arguments — their closing `>` is past the
        // boundary and cannot be mistaken for the
        // type-parameter close (audit item F5). The
        // remaining header slots (`extends /* c */ Base`,
        // `Base /* c */ <Int>`, `implements /* c */ Tr`,
        // after the parent arguments / a trait) claim in
        // source order too.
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
        let parent_pos = c.parent.as_ref().map(|(_, span)| (span.line, span.col));
        let implements_pos = c.implements.first().map(|(_, span)| (span.line, span.col));
        let tp_boundary = parent_pos.or(implements_pos).unwrap_or(header_boundary);
        // Closure23 round 2: `abstract /* c */ class
        // Shape` keeps the comment in the modifier slot
        // (it used to print before the name).
        let head = format!(
            "{}{}{}class",
            if c.is_abstract { "abstract " } else { "" },
            if c.is_final { "final " } else { "" },
            if c.is_sealed { "sealed " } else { "" }
        );
        let head =
            self.claim_modifier_head(&head, (c.span.line, c.span.col), header_boundary, indent);
        // Closure23: lift `where` bound comments out of
        // the queue before any header claim can steal
        // them; they align into the type-parameter list.
        let (where_segments, where_lead) =
            self.extract_where((c.span.line, c.span.col), header_boundary);
        let name_comment = if c.type_params.is_empty() {
            self.take_decl_comment(tp_boundary, &["extends", "implements"], indent)
        } else {
            self.take_decl_comment(tp_boundary, &["<"], indent)
        };
        let tp = self.type_params_text_c(
            &c.type_params,
            (c.span.line, c.span.col),
            header_boundary,
            &where_segments,
            indent,
        );
        // A comment after the name/type parameters, before
        // `extends` / `implements` / `{`.
        let after_tp_comment = self.take_decl_comment(
            tp_boundary,
            &["extends", "implements", "where", "{"],
            indent,
        );
        out.push_str(&format!("{head} {}{name_comment}{tp}", c.name));
        out.push_str(&after_tp_comment);
        if let Some((parent, parent_span)) = &c.parent {
            let parent_pos = (parent_span.line, parent_span.col);
            let before_parent = self.take_tail_comment(parent_pos, &|code| code.is_empty(), indent);
            out.push_str(&format!(" extends{before_parent} {parent}"));
            if !c.parent_args.is_empty() {
                let first_arg = ty_span(&c.parent_args[0]);
                let before_args =
                    self.take_decl_comment((first_arg.line, first_arg.col), &["<"], indent);
                out.push_str(&before_args);
                let mut parts: Vec<String> = Vec::new();
                for (index, t) in c.parent_args.iter().enumerate() {
                    let mut part = self.ty_c(t, indent);
                    if let Some(next) = c.parent_args.get(index + 1) {
                        let next_span = ty_span(next);
                        part.push_str(
                            &self
                                .take_before_comma_comment((next_span.line, next_span.col), indent),
                        );
                    } else {
                        // A comment after the last argument,
                        // before the closing `>` (`Base<Int
                        // /* c */>`), stays inside the angle
                        // brackets (closure22).
                        part.push_str(&self.take_tail_comment(
                            implements_pos.unwrap_or(header_boundary),
                            &|code| code.starts_with('>'),
                            indent,
                        ));
                    }
                    parts.push(part);
                }
                out.push_str(&format!("<{}>", parts.join(", ")));
            }
            let after_parent = self.take_decl_comment(
                implements_pos.unwrap_or(header_boundary),
                &["implements", "where", "{"],
                indent,
            );
            out.push_str(&after_parent);
        }
        if !c.implements.is_empty() {
            let first_pos = implements_pos.expect("implements non-empty");
            let before_impl = self.take_tail_comment(first_pos, &|code| code.is_empty(), indent);
            out.push_str(&format!(" implements{before_impl} "));
            let mut parts: Vec<String> = Vec::new();
            for (index, (name, span)) in c.implements.iter().enumerate() {
                // A comment after the comma, before this
                // trait, leads it (closure23); a comment
                // inside the trait's arguments stays inside
                // them, and one after the trait stays after
                // it, before its comma.
                let lead = if index == 0 {
                    String::new()
                } else {
                    self.take_inline_before((span.line, span.col), indent)
                };
                let boundary = c
                    .implements
                    .get(index + 1)
                    .map(|(_, next)| (next.line, next.col))
                    .unwrap_or(header_boundary);
                let mut part = format!(
                    "{lead}{}",
                    self.trait_use_text_c(name, *span, boundary, indent)
                );
                part.push_str(&self.take_tail_comment(
                    boundary,
                    &|code| code == "," || code.starts_with('{') || code.starts_with('>'),
                    indent,
                ));
                parts.push(part);
            }
            out.push_str(&parts.join(", "));
        }
        // A comment right after `where`, before the first
        // bound parameter, keeps its established placement
        // after the header (`class Box<T> where /* c */
        // T: Named` -> `class Box<T: Named> /* c */ {`);
        // comments inside the bound itself aligned into
        // the type-parameter list above (closure23). The
        // bound-shaped claim remains as a fallback for a
        // clause the extraction could not scan.
        for comment in &where_lead {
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
        let where_comment = self.take_tail_comment(
            header_boundary,
            &|code| {
                code.contains(':')
                    && code.ends_with('{')
                    && code
                        .chars()
                        .all(|c| c.is_alphanumeric() || matches!(c, '_' | ':' | '+' | ',' | '{'))
            },
            indent,
        );
        out.push_str(&where_comment);
        let header_comment = self.take_decl_comment(
            header_boundary,
            &["extends", "implements", "where", "{"],
            indent,
        );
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
                    // Closure23 round 2: `pub /* c */ lazy
                    // cache`, `lazy /* c */ cache` keep
                    // their exact slots.
                    let head = format!(
                        "{}{}{}{}",
                        if field.vis_written {
                            format!("{} ", field.vis.keyword())
                        } else {
                            String::new()
                        },
                        if field.is_lazy { "lazy " } else { "" },
                        if field.is_static { "static " } else { "" },
                        field.name
                    );
                    let head = self.claim_modifier_head(
                        &head,
                        (field.span.line, field.span.col),
                        (ty_span(&field.ty).line, ty_span(&field.ty).col),
                        indent + 1,
                    );
                    let mut line = format!("{pad}    {head}");
                    let comment = self.take_pattern_comment(
                        (ty_span(&field.ty).line, ty_span(&field.ty).col),
                        ":",
                        indent + 1,
                    );
                    let field_ty = self.ty_c(&field.ty, indent + 1);
                    line.push_str(&format!("{comment}: {}", field_ty));
                    if let Some(default) = &field.default {
                        let after_ty = self.take_tail_comment(
                            expr_start(default),
                            &|code| code == "=",
                            indent + 1,
                        );
                        line.push_str(&after_ty);
                        line.push_str(&format!(" = {}", self.expr(default, 0, indent + 1)));
                    }
                    let boundary = next_member_start(
                        &starts,
                        (field.span.line, field.span.col),
                        c.span.end_pos(),
                    );
                    let tail = self.take_member_tail(boundary, indent + 1);
                    line.push_str(&tail);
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
                    // Closure23 round 2: `invariant /* c */
                    // cond` keeps its slot.
                    let head = self.claim_modifier_head(
                        "invariant",
                        (inv.span.line, inv.span.col),
                        (inv.span.line + 50, 1),
                        indent + 1,
                    );
                    let mut line = format!("{pad}    {head} {}", self.expr(inv, 0, indent + 1));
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
            "{pad}{}",
            self.fn_decl(decl, prefix, indent + 1, is_abstract)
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
        for (kw, clause) in requires
            .iter()
            .map(|c| ("requires", c))
            .chain(ensures.iter().map(|c| ("ensures", c)))
        {
            // Closure21: a comment before the clause
            // keyword (`-> Int /* c */ requires ...`) stays
            // with the clause instead of relocating before
            // the clause expression.
            let comment =
                self.take_tail_comment(expr_start(clause), &|code| code == kw, indent + 1);
            out.push('\n');
            out.push_str(&pad);
            if !comment.is_empty() {
                out.push_str(comment.trim_start());
                if !comment.ends_with(&pad) {
                    out.push(' ');
                }
            }
            out.push_str(&format!("{kw} {}", self.expr(clause, 0, indent + 1)));
        }
        out
    }

    /// A function/method/property declaration without leading
    /// annotations or indent pad on the first line. Abstract
    /// declarations end with `;` instead of a body.
    fn fn_decl(&mut self, f: &FnDecl, prefix: &str, indent: usize, is_abstract: bool) -> String {
        // Computed properties are `$get$name` / `$set$name`.
        if let Some(prop) = f.name.strip_prefix("$get$") {
            // Closure23 round 2: `abstract /* c */ get
            // total` keeps the comment in the modifier
            // slot; closure23: `get /* c */ total` keeps
            // it with the property name.
            let head = self.claim_modifier_head(
                &format!("{prefix}get"),
                (f.span.line, f.span.col),
                (ty_span(&f.ret).line, ty_span(&f.ret).col),
                indent,
            );
            let lead = self.extract_before_name(
                (f.span.line, f.span.col),
                prop,
                (ty_span(&f.ret).line, ty_span(&f.ret).col),
                indent,
            );
            // Closure23 round 2: `get total /* c */ ->
            // Int` keeps its slot instead of moving after
            // the arrow.
            let arrow = self.take_tail_comment(
                (ty_span(&f.ret).line, ty_span(&f.ret).col),
                &|code| code == "->",
                indent,
            );
            let ret = self.ty_c(&f.ret, indent);
            let mut sig = format!("{head} {lead}{prop}{arrow} -> {}", ret);
            sig.push_str(&self.clauses(&f.requires, &f.ensures, indent));
            if is_abstract {
                let tail =
                    self.take_tail_comment(f.span.end_pos(), &|code| code.is_empty(), indent);
                sig.push_str(&tail);
                sig.push(';');
                return sig;
            }
            return self.sig_and_body(sig, f, indent);
        }
        if let Some(prop) = f.name.strip_prefix("$set$") {
            let boundary = f
                .params
                .get(1)
                .map(|(_, _, span)| (span.line, span.col))
                .unwrap_or((f.body.span.line, f.body.span.col));
            let head = self.claim_modifier_head(
                &format!("{prefix}set"),
                (f.span.line, f.span.col),
                boundary,
                indent,
            );
            let lead = self.extract_before_name((f.span.line, f.span.col), prop, boundary, indent);
            // Closure23 round 2: `set total /* c */ (v:
            // Int)`, `set total(/* c */ v: Int)` and
            // `set total(v /* c */: Int)` keep their slots.
            let paren = self.take_decl_comment(boundary, &["("], indent);
            let inside = self.take_inline_before(boundary, indent);
            let (value_name, value_ty, value_comment) = match f.params.get(1) {
                Some((n, t, _)) => {
                    let comment =
                        self.take_pattern_comment((ty_span(t).line, ty_span(t).col), ":", indent);
                    let t = self.ty_c(t, indent);
                    (n.clone(), t, comment)
                }
                None => ("value".to_string(), "Int".to_string(), String::new()),
            };
            let mut sig = format!(
                "{head} {lead}{prop}{paren}({inside}{value_name}{value_comment}: {value_ty})"
            );
            sig.push_str(&self.clauses(&f.requires, &f.ensures, indent));
            if is_abstract {
                let tail =
                    self.take_tail_comment(f.span.end_pos(), &|code| code.is_empty(), indent);
                sig.push_str(&tail);
                sig.push(';');
                return sig;
            }
            return self.sig_and_body(sig, f, indent);
        }
        // Closure23 round 2: a comment between a
        // modifier and the next head token (`pub /* c */
        // abstract fn`, `abstract /* c */ fn area`,
        // `pure /* c */ fn`, `lazy /* c */ generator
        // fn`, `async /* c */ fn`) keeps its exact slot
        // instead of printing as a leading comment.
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
        let name_boundary = f
            .params
            .first()
            .map(|(_, _, span)| (span.line, span.col))
            .unwrap_or((ty_span(&f.ret).line, ty_span(&f.ret).col));
        let head = if f.is_init {
            format!("{prefix}{modifiers}init")
        } else if f.async_postfix {
            format!("{prefix}{modifiers}{generator}fn")
        } else {
            format!(
                "{prefix}{modifiers}{generator}{}fn",
                if f.is_async { "async " } else { "" }
            )
        };
        let head =
            self.claim_modifier_head(&head, (f.span.line, f.span.col), name_boundary, indent);
        // Closure23: lift `where` bound comments out of
        // the queue before any signature claim can steal
        // them; they align into the type-parameter list.
        let where_boundary = if is_abstract {
            f.span.end_pos()
        } else {
            (f.body.span.line, f.body.span.col)
        };
        let (where_segments, where_lead) =
            self.extract_where((f.span.line, f.span.col), where_boundary);
        // Closure20: `fn f /* c */ <T>(...)` and
        // `fn f<T> /* c */ (...)` stay with the name.
        let lead = self.extract_before_name(
            (f.span.line, f.span.col),
            if f.is_init { "init" } else { &f.name },
            name_boundary,
            indent,
        );
        let name_comment = if f.type_params.is_empty() {
            String::new()
        } else {
            self.take_decl_comment(name_boundary, &["<"], indent)
        };
        // Closure23: type-parameter interior and bound
        // comments keep their exact slots.
        let tp = self.type_params_text_c(
            &f.type_params,
            (f.span.line, f.span.col),
            name_boundary,
            &where_segments,
            indent,
        );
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
        // Closure21: `fn f() /* c */ -> Int` stays before
        // the arrow instead of relocating after it.
        let arrow = self.take_tail_comment(
            (ty_span(&f.ret).line, ty_span(&f.ret).col),
            &|code| code == "->" || code == "async->",
            indent,
        );
        // A comment before the return type stays in the
        // signature, before the type that followed it.
        let ret_prefix =
            self.take_inline_before((ty_span(&f.ret).line, ty_span(&f.ret).col), indent);
        // `init(params) { ... }` stays in its written form
        // (closure batch 12); semantics are `fn new -> Self`.
        let ret = self.ty_c(&f.ret, indent);
        let mut sig = if f.is_init {
            format!("{head}{name_comment}{tp}{header_comment}({params})")
        } else if f.async_postfix {
            format!(
                "{head} {lead}{}{name_comment}{tp}{header_comment}({params}){arrow} async -> {ret_prefix}{}",
                f.name, ret
            )
        } else {
            format!(
                "{head} {lead}{}{name_comment}{tp}{header_comment}({params}){arrow} -> {ret_prefix}{}",
                f.name, ret
            )
        };
        // A comment before the `where` keyword, and the
        // lead comment right after it, stay after the
        // return type where the clause was written
        // (closure23); bound-interior comments aligned
        // into the type-parameter list above.
        let before_where =
            self.take_tail_comment(where_boundary, &|code| code.starts_with("where"), indent);
        sig.push_str(&before_where);
        for comment in &where_lead {
            if comment.text.starts_with("//") {
                sig.push(' ');
                sig.push_str(&comment.text);
                sig.push('\n');
                sig.push_str(&"    ".repeat(indent));
            } else {
                let pad = "    ".repeat(indent + 1);
                sig.push(' ');
                sig.push_str(&render_comment(&comment.text, &pad));
            }
        }
        sig.push_str(&self.clauses(&f.requires, &f.ensures, indent));
        if is_abstract {
            let tail = self.take_tail_comment(f.span.end_pos(), &|code| code.is_empty(), indent);
            sig.push_str(&tail);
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
        // Closure21: a comment after the signature, right
        // before the body brace (`-> Int /* c */ {`), stays
        // there instead of moving inside the body.
        let tail = self.take_tail_comment(
            (f.body.span.line, f.body.span.col),
            &|code| code.is_empty(),
            indent,
        );
        let sig = format!("{sig}{tail}");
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
            let start = stmt_start(stmt);
            let last = self.take_leading(start, indent + 1, &mut out, prev_end);
            Self::blank_before(&mut out, prev_end, last, start.0);
            let mut text = format!("{pad}{}", self.stmt_str(stmt, indent + 1));
            self.insert_semi_tail(&mut text, span.end_pos(), indent + 1);
            let next_start = b
                .stmts
                .get(index + 1)
                .map(stmt_start)
                .or_else(|| b.tail.as_ref().map(|tail| expr_start(tail)))
                .unwrap_or(end_pos);
            let trailing_end = self.take_trailing(
                span.line,
                span.end_pos().0,
                next_start,
                indent + 1,
                &mut text,
            );
            out.push_str(&text);
            out.push('\n');
            prev_end = Some(stmt_end_line(stmt).max(trailing_end.unwrap_or(0)));
        }
        if let Some(tail) = &b.tail {
            let span = tail.span;
            let start = expr_start(tail);
            let last = self.take_leading(start, indent + 1, &mut out, prev_end);
            Self::blank_before(&mut out, prev_end, last, start.0);
            let mut text = format!("{pad}{}", self.expr_indent(tail, indent + 1));
            // A comment after the tail expression, before
            // the closing brace, stays after it (closure21).
            let tail_comment = self.take_tail_comment(end_pos, &|code| code.is_empty(), indent + 1);
            text.push_str(&tail_comment);
            let trailing_end =
                self.take_trailing(span.line, span.end_pos().0, end_pos, indent + 1, &mut text);
            out.push_str(&text);
            out.push('\n');
            prev_end = Some(span.end_pos().0.max(trailing_end.unwrap_or(0)));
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
            let comment =
                self.take_tail_comment(expr_start(clause), &|code| code == "invariant", indent + 1);
            out.push('\n');
            out.push_str(&pad);
            if !comment.is_empty() {
                out.push_str(comment.trim_start());
                if !comment.ends_with(&pad) {
                    out.push(' ');
                }
            }
            out.push_str(&format!("invariant {}", self.expr(clause, 0, indent + 1)));
        }
        if let Some(variant) = variant {
            let comment =
                self.take_tail_comment(expr_start(variant), &|code| code == "variant", indent + 1);
            out.push('\n');
            out.push_str(&pad);
            if !comment.is_empty() {
                out.push_str(comment.trim_start());
                if !comment.ends_with(&pad) {
                    out.push(' ');
                }
            }
            out.push_str(&format!("variant {}", self.expr(variant, 0, indent + 1)));
        }
        out
    }

    /// `if let PAT = expr && cond` / `while let ...`
    /// header, including the leading keyword. Closure23
    /// round 2: `if /* c */ let ...` and `&& /* c */
    /// let ...` keep their exact slots (they used to
    /// relocate before the scrutinee).
    fn let_chain(
        &mut self,
        segs: &[LetChainSeg],
        kw: &str,
        kw_span: Span,
        indent: usize,
    ) -> String {
        // `kw` is the rendered head before `let`: `if`,
        // `while`, or a labeled `outer: while`.
        let mut parts: Vec<String> = Vec::new();
        for (index, seg) in segs.iter().enumerate() {
            match seg {
                LetChainSeg::Pattern(pat, scrut, let_span) => {
                    let head = if index == 0 {
                        self.claim_modifier_head(
                            &format!("{kw} let"),
                            (kw_span.line, kw_span.col),
                            expr_start(scrut),
                            indent,
                        )
                    } else {
                        self.claim_modifier_head(
                            "let",
                            (let_span.line, let_span.col),
                            expr_start(scrut),
                            indent,
                        )
                    };
                    // Closure21: exact intra-pattern placement,
                    // scanning from just after the `let`.
                    let pat = self.pattern_text_c(
                        pattern(pat),
                        (let_span.line, let_span.col + 3),
                        expr_start(scrut),
                        "=",
                        indent,
                    );
                    parts.push(format!("{head} {pat} = {}", self.expr(scrut, 0, indent)));
                }
                LetChainSeg::Cond(cond) => {
                    if index == 0 {
                        parts.push(format!("{kw} {}", self.expr(cond, 0, indent)));
                    } else {
                        parts.push(self.expr(cond, 0, indent));
                    }
                }
            }
        }
        parts.join(" && ")
    }

    fn stmt_str(&mut self, stmt: &Stmt, indent: usize) -> String {
        match stmt {
            Stmt::Let {
                name,
                span,
                ty: t,
                value,
                mutable,
            } => {
                let kw = if *mutable { "var" } else { "let" };
                let lead = self.extract_before_name(
                    (span.line, span.col),
                    name,
                    t.as_ref()
                        .map(|t| (ty_span(t).line, ty_span(t).col))
                        .unwrap_or_else(|| expr_start(value)),
                    indent,
                );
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
                        // Closure21: `let x: Int /* c */ = 1`
                        // stays after the type.
                        let after_ty =
                            self.take_tail_comment(expr_start(value), &|code| code == "=", indent);
                        let value = self.expr_indent(value, indent);
                        format!("{kw} {lead}{name}{comment}: {t}{after_ty} = {value};")
                    }
                    None => {
                        // Closure23 round 2: `let z /* c */
                        // = (5 |> inc()) + 1` — the code to
                        // the value start includes the
                        // dropped paren.
                        let comment = self.take_tail_comment(
                            expr_start(value),
                            &|code| {
                                code == "="
                                    || (code.starts_with("=(")
                                        && code[1..].chars().all(|c| c == '('))
                            },
                            indent,
                        );
                        format!(
                            "{kw} {lead}{name}{comment} = {};",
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
                let target = self.expr(target, 0, indent);
                // Closure21: `x /* c */ = 1` stays after
                // the assignment target.
                let tail = self.take_tail_comment(
                    expr_start(value),
                    &|code| code == op || code.starts_with(&op),
                    indent,
                );
                format!("{target}{tail} {op} {};", self.expr_indent(value, indent))
            }
            Stmt::GuardLet {
                name,
                span,
                value,
                els,
            } => {
                // Closure23 round 2: `guard /* c */ let
                // v` keeps its exact slot.
                let head = self.claim_modifier_head(
                    "guard let",
                    (span.line, span.col),
                    expr_start(value),
                    indent,
                );
                let lead = self.extract_before_name(
                    (span.line, span.col),
                    name,
                    expr_start(value),
                    indent,
                );
                let comment = self.take_tail_comment(
                    expr_start(value),
                    &|code| {
                        code == "="
                            || (code.starts_with("=(") && code[1..].chars().all(|c| c == '('))
                    },
                    indent,
                );
                let value = self.expr(value, 0, indent);
                let tail = self.take_tail_comment(
                    (els.span.line, els.span.col),
                    &|code| code == "else",
                    indent,
                );
                let after_else = self.take_tail_comment(
                    (els.span.line, els.span.col),
                    &|code| code.is_empty(),
                    indent,
                );
                format!(
                    "{head} {lead}{name}{comment} = {value}{tail} else{after_else} {}",
                    self.block(els, indent)
                )
            }
            Stmt::LocalFn(decl) => {
                // Closure58-a: annotations on a local
                // function print exactly as on a top-level
                // one (they were dropped, silently losing
                // `@must_use`/`@deprecated` on format).
                let pad = "    ".repeat(indent);
                let mut out = String::new();
                self.annotations(&decl.annotations, indent, &mut out);
                out.push_str(&pad);
                out.push_str(&self.fn_decl(decl, "", indent, false));
                out[pad.len()..].to_string()
            }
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
            // Closure23 round 2: `break /* c */ outer;`
            // keeps its exact slot (it used to trail the
            // semicolon).
            Stmt::Break(label, span) => match label {
                Some(label) => {
                    let head = self.claim_modifier_head(
                        &format!("break {label}"),
                        (span.line, span.col),
                        span.end_pos(),
                        indent,
                    );
                    format!("{head};")
                }
                None => "break;".into(),
            },
            Stmt::Continue(label, span) => match label {
                Some(label) => {
                    let head = self.claim_modifier_head(
                        &format!("continue {label}"),
                        (span.line, span.col),
                        span.end_pos(),
                        indent,
                    );
                    format!("{head};")
                }
                None => "continue;".into(),
            },
            Stmt::While {
                cond,
                body,
                label,
                is_loop,
                invariants,
                variant,
                span,
            } => {
                // Closure23 round 2: `outer: /* c */ while`
                // keeps its exact slot.
                let kw = if *is_loop { "loop" } else { "while" };
                let head = match label {
                    Some(label) => format!("{label}: {kw}"),
                    None => kw.to_string(),
                };
                let head = self.claim_modifier_head(
                    &head,
                    (span.line, span.col),
                    if *is_loop {
                        (body.span.line, body.span.col)
                    } else {
                        expr_start(cond)
                    },
                    indent,
                );
                let header = if *is_loop {
                    head
                } else {
                    format!("{head} {}", self.expr(cond, 0, indent))
                };
                let clauses = self.loop_clauses(invariants, variant, indent);
                let tail = self.take_tail_comment(
                    (body.span.line, body.span.col),
                    &|code| code.is_empty(),
                    indent,
                );
                format!("{header}{clauses}{tail} {}", self.block(body, indent))
            }
            Stmt::For {
                name: var,
                span,
                from: start,
                to: end,
                inclusive,
                body,
                label,
                invariants,
                variant,
                ..
            } => {
                // Closure23 round 2: `outer: /* c */ for`
                // keeps its exact slot.
                let head = match label {
                    Some(label) => format!("{label}: for"),
                    None => "for".to_string(),
                };
                let head = self.claim_modifier_head(
                    &head,
                    (span.line, span.col),
                    expr_start(start),
                    indent,
                );
                // Closure18: `for i /* c */ in 0..3`
                // keeps the comment with the binding;
                // it used to relocate after `in`.
                let lead =
                    self.extract_before_name((span.line, span.col), var, expr_start(start), indent);
                let comment = self.take_pattern_comment(expr_start(start), "in", indent);
                let header = format!(
                    "{head} {lead}{var}{comment} in {}{}{}",
                    self.expr(start, 0, indent),
                    if *inclusive { "..=" } else { ".." },
                    self.expr(end, 0, indent)
                );
                let clauses = self.loop_clauses(invariants, variant, indent);
                let tail = self.take_tail_comment(
                    (body.span.line, body.span.col),
                    &|code| code.is_empty(),
                    indent,
                );
                format!("{header}{clauses}{tail} {}", self.block(body, indent))
            }
            Stmt::ForEach {
                name,
                pattern: for_pattern,
                span,
                iter,
                body,
                label,
                invariants,
                variant,
                ..
            } => {
                let head = match label {
                    Some(label) => format!("{label}: for"),
                    None => "for".to_string(),
                };
                let head = self.claim_modifier_head(
                    &head,
                    (span.line, span.col),
                    expr_start(iter),
                    indent,
                );
                // Closure63-a: `for (a, b) in pairs`
                // renders the pattern as written, with
                // interior comments aligned into it
                // (the scan starts just after `for`).
                let header = match for_pattern {
                    Some(pat) => {
                        let rendered = pattern(pat);
                        let pat_text = self.pattern_text_c(
                            rendered,
                            (span.line, span.col + 3),
                            expr_start(iter),
                            "in",
                            indent,
                        );
                        format!("{head} {pat_text} in {}", self.expr(iter, 0, indent))
                    }
                    None => {
                        let lead = self.extract_before_name(
                            (span.line, span.col),
                            name,
                            expr_start(iter),
                            indent,
                        );
                        let comment = self.take_pattern_comment(expr_start(iter), "in", indent);
                        format!(
                            "{head} {lead}{name}{comment} in {}",
                            self.expr(iter, 0, indent)
                        )
                    }
                };
                let clauses = self.loop_clauses(invariants, variant, indent);
                let tail = self.take_tail_comment(
                    (body.span.line, body.span.col),
                    &|code| code.is_empty(),
                    indent,
                );
                format!("{header}{clauses}{tail} {}", self.block(body, indent))
            }
            Stmt::LetTuple {
                names,
                mutable,
                value,
                span,
            } => {
                // Closure21: a comment inside the tuple
                // pattern keeps its exact place
                // (`let (a /* c */, b) = t;`); closure17
                // kept it with the pattern as a whole.
                let kw = if *mutable { "var" } else { "let" };
                let rendered = format!(
                    "({}{})",
                    names.join(", "),
                    if names.len() == 1 { "," } else { "" }
                );
                let pat = self.pattern_text_c(
                    rendered,
                    (span.line, span.col + kw.len()),
                    expr_start(value),
                    "=",
                    indent,
                );
                format!("{kw} {pat} = {};", self.expr_indent(value, indent))
            }
            Stmt::IfLet {
                segs,
                then,
                els,
                span,
            } => {
                let header = self.let_chain(segs, "if", *span, indent);
                let tail = self.take_tail_comment(
                    (then.span.line, then.span.col),
                    &|code| code.is_empty(),
                    indent,
                );
                let mut s = format!("{header}{tail} {}", self.block(then, indent));
                if let Some(b) = els {
                    let boundary = match &**b {
                        StmtOrBlock::Block(b) => (b.span.line, b.span.col),
                        StmtOrBlock::If(inner) => {
                            let span = stmt_span(inner);
                            (span.line, span.col)
                        }
                    };
                    let else_tail =
                        self.take_tail_comment(boundary, &|code| code == "else", indent);
                    // Closure23: `else /* c */ {` / `else
                    // /* c */ if` keeps its comment.
                    let after_else = self.take_tail_comment(
                        boundary,
                        &|code| code.is_empty() || code == "if",
                        indent,
                    );
                    s.push_str(&else_tail);
                    match &**b {
                        StmtOrBlock::Block(b) => {
                            s.push_str(&format!(" else{after_else} {}", self.block(b, indent)))
                        }
                        StmtOrBlock::If(inner) => s.push_str(&format!(
                            " else{after_else} {}",
                            self.stmt_str(inner, indent)
                        )),
                    }
                }
                s
            }
            Stmt::WhileLet {
                segs,
                body,
                label,
                span,
            } => {
                let kw = match label {
                    Some(label) => format!("{label}: while"),
                    None => "while".to_string(),
                };
                let header = self.let_chain(segs, &kw, *span, indent);
                let tail = self.take_tail_comment(
                    (body.span.line, body.span.col),
                    &|code| code.is_empty(),
                    indent,
                );
                format!("{header}{tail} {}", self.block(body, indent))
            }
            Stmt::LetPattern {
                pattern: pat,
                mutable,
                value,
                els,
                span,
            } => {
                let kw = if *mutable { "var" } else { "let" };
                // Closure21: exact intra-pattern placement.
                let pat = self.pattern_text_c(
                    pattern(pat),
                    (span.line, span.col + kw.len()),
                    expr_start(value),
                    "=",
                    indent,
                );
                match els {
                    Some(els) => {
                        let value = self.expr(value, 0, indent);
                        let tail = self.take_tail_comment(
                            (els.span.line, els.span.col),
                            &|code| code == "else",
                            indent,
                        );
                        let after_else = self.take_tail_comment(
                            (els.span.line, els.span.col),
                            &|code| code.is_empty(),
                            indent,
                        );
                        let els = self.block(els, indent);
                        format!("{kw} {pat} = {value}{tail} else{after_else} {els}")
                    }
                    None => {
                        let value = self.expr_indent(value, indent);
                        format!("{kw} {pat} = {value};")
                    }
                }
            }
            Stmt::If {
                cond, then, els, ..
            } => {
                let cond = self.expr(cond, 0, indent);
                // Closure21: `if cond /* c */ {` and
                // `} /* c */ else {` keep their comments.
                let tail = self.take_tail_comment(
                    (then.span.line, then.span.col),
                    &|code| code.is_empty(),
                    indent,
                );
                let mut s = format!("if {cond}{tail} {}", self.block(then, indent));
                if let Some(b) = els {
                    let boundary = match &**b {
                        StmtOrBlock::Block(b) => (b.span.line, b.span.col),
                        StmtOrBlock::If(inner) => {
                            let span = stmt_span(inner);
                            (span.line, span.col)
                        }
                    };
                    let else_tail =
                        self.take_tail_comment(boundary, &|code| code == "else", indent);
                    // Closure23: `else /* c */ {` / `else
                    // /* c */ if` keeps its comment.
                    let after_else = self.take_tail_comment(
                        boundary,
                        &|code| code.is_empty() || code == "if",
                        indent,
                    );
                    s.push_str(&else_tail);
                    match &**b {
                        StmtOrBlock::Block(b) => {
                            s.push_str(&format!(" else{after_else} {}", self.block(b, indent)))
                        }
                        StmtOrBlock::If(inner) => s.push_str(&format!(
                            " else{after_else} {}",
                            self.stmt_str(inner, indent)
                        )),
                    }
                }
                s
            }
        }
    }

    fn expr_indent(&mut self, e: &Expr, indent: usize) -> String {
        // Closure22: kinds that delegate to `expr` go
        // there directly, so its dropped-paren comment
        // claim sees the pending lead comment; the
        // block-like kinds rendered here get the same
        // claim around their body.
        match &e.kind {
            ExprKind::Block(_)
            | ExprKind::Defer(_)
            | ExprKind::DeferExpr(_)
            | ExprKind::Guard { .. }
            | ExprKind::Select(_)
            | ExprKind::If(_, _, _)
            | ExprKind::IfLet(_, _, _)
            | ExprKind::Match(_, _)
            | ExprKind::When(_, _) => {
                let grouped = self.grouped_paren(e);
                let lead_inside = grouped
                    && self.peek_comment().is_some_and(|comment| {
                        (comment.line, comment.col) < expr_start(e)
                            && matches!(
                                self.prev_non_ws((comment.line, comment.col)),
                                Some(('(', _))
                            )
                    });
                let prefix = self.take_inline_before(expr_start(e), indent);
                let body = self.expr_indent_inner(e, indent);
                if !grouped {
                    return format!("{prefix}{body}");
                }
                let tail = self.take_tail_comment(
                    e.span.end_pos(),
                    &|code| code.chars().all(|c| c == ')'),
                    indent,
                );
                if !lead_inside && tail.is_empty() {
                    format!("{prefix}{body}")
                } else {
                    format!("({prefix}{body}{tail})")
                }
            }
            _ => self.expr(e, 0, indent),
        }
    }

    fn expr_indent_inner(&mut self, e: &Expr, indent: usize) -> String {
        match &e.kind {
            ExprKind::Block(b) => self.block(b, indent),
            ExprKind::Defer(b) => {
                let tail = self.take_tail_comment(
                    (b.span.line, b.span.col),
                    &|code| code.is_empty(),
                    indent,
                );
                format!("defer{tail} {}", self.block(b, indent))
            }
            ExprKind::DeferExpr(inner) => {
                format!("defer {}", self.expr(inner, 0, indent))
            }
            ExprKind::Guard { cond, els } => {
                let cond = self.expr(cond, 0, indent);
                let tail = self.take_tail_comment(
                    (els.span.line, els.span.col),
                    &|code| code == "else",
                    indent,
                );
                format!("guard {cond}{tail} else {}", self.block(els, indent))
            }
            ExprKind::Select(arms) => {
                let pad = "    ".repeat(indent + 1);
                let close = "    ".repeat(indent);
                // Closure23 round 2: `select /* c */ {`.
                let head_tail = match arms.first() {
                    Some(first) => self.take_tail_comment(
                        (first.span.line, first.span.col),
                        &|code| code == "{",
                        indent,
                    ),
                    None => String::new(),
                };
                let mut s = format!("select{head_tail} {{\n");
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
                            // Closure23 round 2: `v /* c */ =
                            // ch.recv()` and `ch /* c */ .
                            // recv /* c */ ()` keep slots.
                            let bind_comment = self.take_tail_comment(
                                expr_start(channel),
                                &|code| code == "=",
                                indent + 1,
                            );
                            match binding {
                                Some(name) => line.push_str(&format!("{name}{bind_comment} = ")),
                                None => line.push_str(&format!("_{bind_comment} = ")),
                            }
                            let channel = self.expr(channel, 10, indent + 1);
                            let before_dot = self.take_tail_comment(
                                (arm.body.span.line, arm.body.span.col),
                                &|code| code.starts_with(".recv"),
                                indent + 1,
                            );
                            let after_dot = self.take_tail_comment(
                                (arm.body.span.line, arm.body.span.col),
                                &|code| code == "recv()" || code == "recv()=>",
                                indent + 1,
                            );
                            let paren = self.take_decl_comment(
                                (arm.body.span.line, arm.body.span.col),
                                &["()"],
                                indent + 1,
                            );
                            // `recv(/* c */)` stays inside.
                            let inside = self.take_tail_comment(
                                (arm.body.span.line, arm.body.span.col),
                                &|code| code == ")=>" || code == ")",
                                indent + 1,
                            );
                            let after_dot = if after_dot.ends_with("*/") {
                                format!("{after_dot} ")
                            } else {
                                after_dot
                            };
                            line.push_str(&format!(
                                "{channel}{before_dot}.{after_dot}recv{paren}({inside})"
                            ));
                        }
                        SelectArmKind::Send {
                            binding,
                            channel,
                            value,
                        } => {
                            let bind_comment = if binding.is_some() {
                                self.take_tail_comment(
                                    expr_start(channel),
                                    &|code| code == "=",
                                    indent + 1,
                                )
                            } else {
                                String::new()
                            };
                            if let Some(name) = binding {
                                line.push_str(&format!("{name}{bind_comment} = "));
                            }
                            let channel = self.expr(channel, 10, indent + 1);
                            let before_dot = self.take_tail_comment(
                                expr_start(value),
                                &|code| code.starts_with(".send"),
                                indent + 1,
                            );
                            let after_dot = self.take_tail_comment(
                                expr_start(value),
                                &|code| code == "send(",
                                indent + 1,
                            );
                            let paren =
                                self.take_decl_comment(expr_start(value), &["("], indent + 1);
                            let value = self.expr(value, 0, indent + 1);
                            let close = self.take_tail_comment(
                                (arm.body.span.line, arm.body.span.col),
                                &|code| code == ")=>" || code == ")",
                                indent + 1,
                            );
                            let after_dot = if after_dot.ends_with("*/") {
                                format!("{after_dot} ")
                            } else {
                                after_dot
                            };
                            line.push_str(&format!(
                                "{channel}{before_dot}.{after_dot}send{paren}({value}{close})"
                            ));
                        }
                        SelectArmKind::Timeout(ms) => {
                            // Closure23 round 2: `timeout /* c */
                            // (ms)` keeps its slot.
                            let paren = self.take_decl_comment(expr_start(ms), &["("], indent + 1);
                            let ms = self.expr(ms, 0, indent + 1);
                            let close = self.take_tail_comment(
                                (arm.body.span.line, arm.body.span.col),
                                &|code| code == ")=>" || code == ")",
                                indent + 1,
                            );
                            line.push_str(&format!("timeout{paren}({ms}{close})"))
                        }
                        SelectArmKind::Default => {
                            // `default /* c */ =>` is claimed
                            // by the header tail below.
                            line.push_str("default")
                        }
                    }
                    // Closure21: header/body tail comments
                    // stay before `=>` / the arm comma.
                    let header_tail = self.take_tail_comment(
                        (arm.body.span.line, arm.body.span.col),
                        &|code| code == "=>",
                        indent + 1,
                    );
                    line.push_str(&header_tail);
                    let after_arrow = self.take_tail_comment(
                        (arm.body.span.line, arm.body.span.col),
                        &|code| code.is_empty(),
                        indent + 1,
                    );
                    line.push_str(&format!(" =>{after_arrow} "));
                    line.push_str(&self.block(&arm.body, indent + 1));
                    let next_start = arms
                        .get(index + 1)
                        .map(|next| (next.span.line, next.span.col))
                        .unwrap_or_else(|| e.span.end_pos());
                    let body_tail = self.take_member_tail(next_start, indent + 1);
                    line.push_str(&body_tail);
                    line.push(',');
                    // A trailing comment after the whole
                    // match/select (`} /* c */;`) is not
                    // the last arm's trailing comment.
                    let trailing_before = if index + 1 < arms.len() {
                        next_start
                    } else {
                        self.own_close_pos(arm.span.end_pos(), e.span.end_pos())
                    };
                    self.take_trailing(
                        arm.span.line,
                        arm.span.end_pos().0,
                        trailing_before,
                        indent + 1,
                        &mut line,
                    );
                    s.push_str(&line);
                    s.push('\n');
                    prev_end = Some(arm.span.end_pos().0);
                }
                self.take_leading_inside_close(
                    arms.last()
                        .map(|arm| arm.span.end_pos())
                        .unwrap_or((e.span.line, e.span.col)),
                    e.span.end_pos(),
                    indent + 1,
                    &mut s,
                    prev_end,
                );
                s.push_str(&close);
                s.push('}');
                s
            }
            ExprKind::If(cond, then, els) => {
                let cond = self.expr(cond, 0, indent);
                let tail = self.take_tail_comment(
                    (then.span.line, then.span.col),
                    &|code| code.is_empty(),
                    indent,
                );
                let then = self.block(then, indent);
                let else_tail = self.take_tail_comment(
                    (els.span.line, els.span.col),
                    &|code| code == "else",
                    indent,
                );
                let after_else = self.take_tail_comment(
                    (els.span.line, els.span.col),
                    &|code| code.is_empty(),
                    indent,
                );
                format!(
                    "if {cond}{tail} {then}{else_tail} else{after_else} {}",
                    self.block(els, indent)
                )
            }
            ExprKind::IfLet(segs, then, els) => {
                let header = self.let_chain(segs, "if", e.span, indent);
                let tail = self.take_tail_comment(
                    (then.span.line, then.span.col),
                    &|code| code.is_empty(),
                    indent,
                );
                let then = self.block(then, indent);
                let else_tail = self.take_tail_comment(
                    (els.span.line, els.span.col),
                    &|code| code == "else",
                    indent,
                );
                let after_else = self.take_tail_comment(
                    (els.span.line, els.span.col),
                    &|code| code.is_empty(),
                    indent,
                );
                format!(
                    "{header}{tail} {then}{else_tail} else{after_else} {}",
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
                let scrut = self.expr(scrut, 0, indent);
                // Closure21: `match v /* c */ {` stays after
                // the scrutinee instead of moving inside.
                let scrut_tail = match arms.first() {
                    Some(first) => self.take_tail_comment(
                        (first.span.line, first.span.col),
                        &|code| code == "{",
                        indent,
                    ),
                    None => String::new(),
                };
                let mut s = format!("{kw} {scrut}{scrut_tail} {{\n");
                let mut prev_end = None;
                for (index, arm) in arms.iter().enumerate() {
                    let last = self.take_leading(
                        (arm.span.line, arm.span.col),
                        indent + 1,
                        &mut s,
                        prev_end,
                    );
                    Self::blank_before(&mut s, prev_end, last, arm.span.line);
                    // A comment inside the pattern keeps its
                    // exact place (closure21; closure16 kept
                    // it with the pattern as a whole).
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
                    let pat = self.pattern_text_c(
                        pattern(&arm.pattern),
                        (arm.span.line, arm.span.col),
                        boundary,
                        marker,
                        indent + 1,
                    );
                    let mut line = format!("{pad}{pat}");
                    if let Some(guard) = &arm.guard {
                        line.push_str(&format!(" if {}", self.expr(guard, 0, indent + 1)));
                        // Closure21: guard tail before `=>`.
                        let guard_tail = self.take_tail_comment(
                            match &arm.body {
                                ArmBody::Expr(body) => expr_start(body),
                                ArmBody::Block(block) => (block.span.line, block.span.col),
                            },
                            &|code| code == "=>",
                            indent + 1,
                        );
                        line.push_str(&guard_tail);
                    }
                    // Closure23: `=> /* c */ {` keeps its
                    // comment before the block.
                    let after_arrow = match &arm.body {
                        ArmBody::Block(b) => self.take_tail_comment(
                            (b.span.line, b.span.col),
                            &|code| code.is_empty(),
                            indent + 1,
                        ),
                        ArmBody::Expr(_) => String::new(),
                    };
                    line.push_str(&format!(" =>{after_arrow} "));
                    match &arm.body {
                        ArmBody::Expr(e) => line.push_str(&self.expr_indent(e, indent + 1)),
                        ArmBody::Block(b) => line.push_str(&self.block(b, indent + 1)),
                    }
                    let next_start = arms
                        .get(index + 1)
                        .map(|next| (next.span.line, next.span.col))
                        .unwrap_or_else(|| e.span.end_pos());
                    // Closure21: arm body tail before the
                    // comma (`1 => 2 + 3 /* c */,`) .
                    let body_tail = self.take_member_tail(next_start, indent + 1);
                    line.push_str(&body_tail);
                    line.push(',');
                    // A trailing comment after the whole
                    // match/select (`} /* c */;`) is not
                    // the last arm's trailing comment.
                    let trailing_before = if index + 1 < arms.len() {
                        next_start
                    } else {
                        self.own_close_pos(arm.span.end_pos(), e.span.end_pos())
                    };
                    self.take_trailing(
                        arm.span.line,
                        arm.span.end_pos().0,
                        trailing_before,
                        indent + 1,
                        &mut line,
                    );
                    s.push_str(&line);
                    s.push('\n');
                    prev_end = Some(arm.span.end_pos().0);
                }
                self.take_leading_inside_close(
                    arms.last()
                        .map(|arm| arm.span.end_pos())
                        .unwrap_or((e.span.line, e.span.col)),
                    e.span.end_pos(),
                    indent + 1,
                    &mut s,
                    prev_end,
                );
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
        // Closure22 stage 9: a comment inside dropped
        // parentheses (`let x = (1 + 2 /* c */);`,
        // `(/* c */ a) + b`) prints in place: the
        // parentheses are re-printed around it instead of
        // the comment relocating after the `;` or before
        // the following operator. Without such a comment
        // the parentheses stay dropped, as before.
        let grouped = self.grouped_paren(e);
        let lead_inside = grouped
            && self.peek_comment().is_some_and(|comment| {
                (comment.line, comment.col) < expr_start(e)
                    && matches!(
                        self.prev_non_ws((comment.line, comment.col)),
                        Some(('(', _))
                    )
            });
        // Closure23 round 2: a composite whose leftmost
        // sub-expression is grouped leaves a comment
        // after the `(` for that sub-expression, so it
        // prints inside the parentheses.
        let prefix = if matches!(
            e.kind,
            ExprKind::Binary(..)
                | ExprKind::Coalesce(..)
                | ExprKind::Pipeline(..)
                | ExprKind::Call(..)
                | ExprKind::Field(..)
                | ExprKind::Index(..)
                | ExprKind::Try(..)
                | ExprKind::SafeNav(..)
        ) {
            self.take_inline_before_deferring_grouped(expr_start(e), indent)
        } else {
            self.take_inline_before(expr_start(e), indent)
        };
        let body = self.expr_inner(e, parent_prec, indent);
        if !grouped {
            return format!("{prefix}{body}");
        }
        let tail = self.take_tail_comment(
            e.span.end_pos(),
            &|code| code.chars().all(|c| c == ')'),
            indent,
        );
        if !lead_inside && tail.is_empty() {
            return format!("{prefix}{body}");
        }
        // A precedence-wrapped body already carries the
        // parentheses (`(1 + 2) * 3`): put the comments
        // inside those instead of doubling them.
        let prec_wrapped = match &e.kind {
            ExprKind::Binary(op, _, _) => prec(*op) < parent_prec,
            ExprKind::Coalesce(_, _) => parent_prec > 1,
            ExprKind::Pipeline(_, _) => parent_prec > 0,
            ExprKind::Unary(_, _) => parent_prec >= 9,
            ExprKind::Try(_) => parent_prec > 9,
            ExprKind::Num(v) => parent_prec >= 9 && v.render().starts_with('-'),
            _ => false,
        };
        if prec_wrapped && body.starts_with('(') && body.ends_with(')') {
            format!("({prefix}{}{tail})", &body[1..body.len() - 1])
        } else {
            format!("({prefix}{body}{tail})")
        }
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
            ExprKind::Str(s) => self.str_literal(e.span, s),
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
            ExprKind::Try(inner) => {
                // Closure23 round 2: `f() /* c */ ?`.
                let inner = self.expr(inner, 10, indent);
                let before = self.take_tail_comment(
                    (e.span.line, e.span.col),
                    &|code| code.is_empty(),
                    indent,
                );
                let s = format!("{inner}{before}?");
                // Closure54-a: a `?` in postfix/unary
                // position keeps its parentheses:
                // `(g()?).abs()` formatted to `g()?.abs()`,
                // which re-parses as safe navigation.
                if parent_prec > 9 {
                    format!("({s})")
                } else {
                    s
                }
            }
            ExprKind::Yield(inner) => format!("yield {}", self.expr(inner, 0, indent)),
            ExprKind::YieldFrom(inner) => {
                // Closure23 round 2: `yield /* c */ from
                // xs` keeps its exact slot.
                let head = self.claim_modifier_head(
                    "yield from",
                    (e.span.line, e.span.col),
                    expr_start(inner),
                    indent,
                );
                format!("{head} {}", self.expr(inner, 0, indent))
            }
            ExprKind::MacroCall(name, args) => {
                // Closure23 round 2: `twice /* c */ !(1)`
                // and `twice! /* c */ (1)` keep their
                // slots instead of moving inside the args.
                let boundary = args
                    .first()
                    .map(expr_start)
                    .unwrap_or_else(|| e.span.end_pos());
                let head = self.claim_head_tokens(
                    &format!("{name}!"),
                    (e.span.line, e.span.col),
                    boundary,
                    indent,
                );
                let paren = self.take_decl_comment(boundary, &["("], indent);
                let args = self.expr_list(args, indent);
                let close = self.take_close_comment(e, indent);
                format!("{head}{paren}({args}{close})")
            }
            ExprKind::NamedArg(name, value) => {
                let comment = self.take_pattern_comment(expr_start(value), ":", indent);
                format!("{name}{comment}: {}", self.expr(value, 0, indent))
            }
            ExprKind::Spread(inner) => format!("...{}", self.expr(inner, 10, indent)),
            ExprKind::IfLet(segs, then, els) => {
                let s = format!(
                    "{} {} else {}",
                    self.let_chain(segs, "if", e.span, indent),
                    self.block(then, indent),
                    self.block(els, indent)
                );
                // Closure53-a: postfix position needs the
                // parentheses the source had (see below).
                if parent_prec >= 9 {
                    format!("({s})")
                } else {
                    s
                }
            }
            ExprKind::SafeNav(recv, field, args) => {
                // Closure23 round 2: `a /* c */ ?.b`,
                // `a?. /* c */ b`, `a?.b /* c */ ()`.
                let recv = self.expr(recv, 10, indent);
                let before = self.take_tail_comment(
                    (e.span.line, e.span.col),
                    &|code| code.is_empty(),
                    indent,
                );
                let after = self.take_after_token((e.span.line, e.span.col), 2, indent);
                match args {
                    Some(args) => {
                        let boundary = args
                            .first()
                            .map(expr_start)
                            .unwrap_or_else(|| e.span.end_pos());
                        let paren = self.take_decl_comment(boundary, &["("], indent);
                        let args = self.expr_list(args, indent);
                        let close = self.take_close_comment(e, indent);
                        format!("{recv}{before}?.{after}{field}{paren}({args}{close})")
                    }
                    None => format!("{recv}{before}?.{after}{field}"),
                }
            }
            ExprKind::Coalesce(lhs, rhs) => {
                let lhs = self.expr(lhs, 1, indent);
                let before_op =
                    self.take_tail_comment(expr_start(rhs), &|code| code == "??", indent);
                let s = format!("{lhs}{before_op} ?? {}", self.expr(rhs, 1, indent));
                if parent_prec > 1 {
                    format!("({s})")
                } else {
                    s
                }
            }
            ExprKind::Pipeline(lhs, rhs) => {
                // Closure23 round 2: the pipeline prints
                // as written instead of desugaring to the
                // call, so a comment before or after `|>`
                // keeps its exact slot (`x /* c */ |> f()`,
                // `x |> /* c */ f()`; both used to relocate
                // before the desugared call). It binds
                // loosest: the left side is a coalesce-level
                // expression (a nested pipeline there is the
                // left-associative chain and needs no
                // parentheses), the right side is unary.
                let lhs = match &lhs.kind {
                    ExprKind::Pipeline(_, _) => self.expr(lhs, 0, indent),
                    _ => self.expr(lhs, 1, indent),
                };
                let before_op =
                    self.take_tail_comment(expr_start(rhs), &|code| code == "|>", indent);
                let s = format!("{lhs}{before_op} |> {}", self.expr(rhs, 10, indent));
                if parent_prec > 0 {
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
            ExprKind::Await(inner) => {
                let s = format!("await {}", self.expr(inner, 10, indent));
                if parent_prec >= 9 {
                    format!("({s})")
                } else {
                    s
                }
            }
            ExprKind::Lambda { params, ret, body }
            | ExprKind::AsyncLambda { params, ret, body } => {
                // Closure23 round 2: `async /* c */ |x|`
                // keeps its exact slot (it used to move
                // inside the pipes).
                let async_prefix = if matches!(e.kind, ExprKind::AsyncLambda { .. }) {
                    let boundary = params
                        .first()
                        .map(|(_, _, span)| (span.line, span.col))
                        .unwrap_or((body.span.line, body.span.col));
                    let head = self.claim_modifier_head(
                        "async |",
                        (e.span.line, e.span.col),
                        boundary,
                        indent,
                    );
                    // The head already carries the opening
                    // pipe; the formats below add theirs,
                    // so keep only the part before it.
                    head.trim_end_matches('|').to_string()
                } else {
                    String::new()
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
                // Closure21: a comment after the closing
                // pipe stays there in every body form:
                // `|x| /* c */ -> Int { ... }`,
                // `|x| -> Int /* c */ { ... }` and
                // `|x| /* c */ { ... }` used to relocate
                // after the arrow or inside the block (the
                // expression-body form already kept it).
                let r = match ret {
                    Some(t) => {
                        let arrow = self.take_tail_comment(
                            (ty_span(t).line, ty_span(t).col),
                            &|code| code == "->",
                            indent,
                        );
                        let t = self.ty_c(t, indent);
                        format!("{arrow} -> {}", t)
                    }
                    None => String::new(),
                };
                let s = match &body.kind {
                    ExprKind::Block(b) => {
                        let tail = self.take_tail_comment(
                            (b.span.line, b.span.col),
                            &|code| code.is_empty(),
                            indent,
                        );
                        format!("{async_prefix}|{ps}|{r}{tail} {}", self.block(b, indent))
                    }
                    _ => {
                        // With a return type, the body prefix
                        // claim would move a ret-tail comment
                        // to the same place; claim it here so
                        // the spacing is canonical either way.
                        let tail = if ret.is_some() {
                            self.take_tail_comment(
                                expr_start(body),
                                &|code| code.is_empty(),
                                indent,
                            )
                        } else {
                            String::new()
                        };
                        format!(
                            "{async_prefix}|{ps}|{r}{tail} {}",
                            self.expr(body, 0, indent)
                        )
                    }
                };
                // Closure53-a: `(|v| v + 1)(41)` formatted to
                // `|v| v + 1(41)`, calling the body instead.
                if parent_prec >= 9 {
                    format!("({s})")
                } else {
                    s
                }
            }
            ExprKind::GenericCall(name, type_args, args) => {
                // Closure23 round 2: every head slot keeps
                // its comment (`s /* c */ .get::<T>()`,
                // `s. /* c */ get /* c */ :: /* c */ <T
                // /* c */> /* c */ ()`, and the plain
                // `f /* c */ ::<T>()` form).
                let arg_boundary = args
                    .first()
                    .map(expr_start)
                    .unwrap_or_else(|| e.span.end_pos());
                if let Some(method) = name.strip_prefix("$method$") {
                    if !args.is_empty() {
                        let recv = self.expr(&args[0], 10, indent);
                        let before_dot = self.take_tail_comment(
                            (e.span.line, e.span.col),
                            &|code| code.is_empty(),
                            indent,
                        );
                        let after_dot = self.take_after_token((e.span.line, e.span.col), 1, indent);
                        let ty_boundary = type_args
                            .first()
                            .map(|t| (ty_span(t).line, ty_span(t).col))
                            .unwrap_or(arg_boundary);
                        let before_colons = self.take_decl_comment(ty_boundary, &["::<"], indent);
                        let after_colons = self.take_decl_comment(ty_boundary, &["<"], indent);
                        let parts = self.ty_seq_tail(
                            type_args,
                            arg_boundary,
                            &|code| code.starts_with('>'),
                            indent,
                        );
                        let paren = self.take_decl_comment(arg_boundary, &["("], indent);
                        let rest = self.expr_list(&args[1..], indent);
                        let close = self.take_close_comment(e, indent);
                        return format!(
                            "{recv}{before_dot}.{after_dot}{method}{before_colons}::{after_colons}<{}>{paren}({rest}{close})",
                            parts.join(", ")
                        );
                    }
                }
                let ty_boundary = type_args
                    .first()
                    .map(|t| (ty_span(t).line, ty_span(t).col))
                    .unwrap_or(arg_boundary);
                let head = self.claim_head_tokens(
                    &format!("{name}::<"),
                    (e.span.line, e.span.col),
                    ty_boundary,
                    indent,
                );
                let parts = self.ty_seq_tail(
                    type_args,
                    arg_boundary,
                    &|code| code.starts_with('>'),
                    indent,
                );
                let paren = self.take_decl_comment(arg_boundary, &["("], indent);
                let args = self.expr_list(args, indent);
                let close = self.take_close_comment(e, indent);
                format!("{head}{}>{paren}({args}{close})", parts.join(", "))
            }
            ExprKind::ListLit(items) => {
                let items = self.expr_list(items, indent);
                let close = self.take_close_comment(e, indent);
                format!("[{items}{close}]")
            }
            ExprKind::Qualified(parts) => {
                // Closure23 round 2: `A /* c */ ::make`
                // and `A:: /* c */ make`.
                self.claim_head_tokens(
                    &parts.join("::"),
                    (e.span.line, e.span.col),
                    (e.span.line + 50, 1),
                    indent,
                )
            }
            ExprKind::StructLit(name, fields) => {
                if fields.is_empty() {
                    let name = self.claim_head_tokens(
                        name,
                        (e.span.line, e.span.col),
                        e.span.end_pos(),
                        indent,
                    );
                    let header = self.take_tail_comment(
                        e.span.end_pos(),
                        &|code| code == "{}" || code == "{",
                        indent,
                    );
                    let close = self.take_close_comment(e, indent);
                    if close.is_empty() {
                        format!("{name}{header} {{}}")
                    } else {
                        format!("{name}{header} {{{close} }}")
                    }
                } else {
                    // Closure23: `Point /* c */ { x: 1 }`
                    // and `{ x: 1, /* c */ y: 2 }` keep
                    // their comments in place.
                    let name = self.claim_head_tokens(
                        name,
                        (e.span.line, e.span.col),
                        (fields[0].2.line, fields[0].2.col),
                        indent,
                    );
                    let header = self.take_tail_comment(
                        (fields[0].2.line, fields[0].2.col),
                        &|code| code == "{",
                        indent,
                    );
                    let mut parts: Vec<String> = Vec::new();
                    for (index, (n, v, fspan)) in fields.iter().enumerate() {
                        let lead = self.take_inline_before((fspan.line, fspan.col), indent);
                        // Closure19: `x /* c */: 1` keeps
                        // the comment with the field name;
                        // claim before the value renders.
                        let comment = self.take_pattern_comment(expr_start(v), ":", indent);
                        let v = self.expr(v, 0, indent);
                        let mut part = format!("{lead}{n}{comment}: {v}");
                        if let Some((_, next_v, _)) = fields.get(index + 1) {
                            part.push_str(
                                &self.take_before_comma_comment(expr_start(next_v), indent),
                            );
                        }
                        parts.push(part);
                    }
                    let close = self.take_close_comment(e, indent);
                    format!("{name}{header} {{ {}{close} }}", parts.join(", "))
                }
            }
            ExprKind::Call(callee, args) => {
                // Closure23 round 2: `inc /* c */ ()`
                // keeps its slot instead of moving inside
                // the parentheses.
                let callee = self.expr(callee, 10, indent);
                let boundary = args
                    .first()
                    .map(expr_start)
                    .unwrap_or_else(|| e.span.end_pos());
                let paren = self.take_decl_comment(boundary, &["("], indent);
                let args = self.expr_list(args, indent);
                let close = self.take_close_comment(e, indent);
                format!("{callee}{paren}({args}{close})")
            }
            ExprKind::Field(recv, name) => {
                // Closure23 round 2: `self /* c */ .side`
                // and `self. /* c */ side`.
                let recv = self.expr(recv, 10, indent);
                let before = self.take_tail_comment(
                    (e.span.line, e.span.col),
                    &|code| code.is_empty(),
                    indent,
                );
                let after = self.take_after_token((e.span.line, e.span.col), 1, indent);
                format!("{recv}{before}.{after}{name}")
            }
            ExprKind::Index(recv, index) => {
                // Closure23 round 2: `xs /* c */ [0]`.
                let recv = self.expr(recv, 10, indent);
                let before = self.take_tail_comment(
                    (e.span.line, e.span.col),
                    &|code| code.is_empty(),
                    indent,
                );
                let index = self.expr(index, 0, indent);
                let close = self.take_close_comment(e, indent);
                format!("{recv}{before}[{index}{close}]")
            }
            ExprKind::Unary(op, inner) => {
                let prefix = match op {
                    UnOp::Neg => "-",
                    UnOp::Not => "!",
                    UnOp::Ref => "&",
                    UnOp::RefMut => "&mut ",
                    UnOp::BitNot => "~",
                };
                let s = format!("{prefix}{}", self.expr(inner, 10, indent));
                if parent_prec >= 9 {
                    format!("({s})")
                } else {
                    s
                }
            }
            ExprKind::Binary(op, lhs, rhs) => {
                let op = *op;
                let p = prec(op);
                let lhs = self.expr(lhs, p, indent);
                // Closure23: `a /* c */ + b` keeps the
                // comment before the operator; it used to
                // move after it (`a + /* c */ b`).
                let before_op =
                    self.take_tail_comment(expr_start(rhs), &|code| code == op_str(op), indent);
                let s = format!(
                    "{lhs}{before_op} {} {}",
                    op_str(op),
                    self.expr(rhs, p + 1, indent)
                );
                if p < parent_prec {
                    format!("({s})")
                } else {
                    s
                }
            }
            ExprKind::Block(b) => {
                let s = self.block(b, indent);
                if parent_prec >= 9 {
                    format!("({s})")
                } else {
                    s
                }
            }
            ExprKind::If(..)
            | ExprKind::Match(..)
            | ExprKind::When(..)
            | ExprKind::Defer(_)
            | ExprKind::DeferExpr(_)
            | ExprKind::Select(_)
            | ExprKind::Guard { .. } => {
                let s = self.expr_indent(e, indent);
                // Closure53-a: a block-like expression in
                // postfix position (`(if c { a } else { b }).x
                // = 9`, `(match n { _ => xs })[0]`) lost its
                // parentheses and formatted to code that no
                // longer parsed, or parsed as a statement
                // followed by `.x`.
                if parent_prec >= 9 {
                    format!("({s})")
                } else {
                    s
                }
            }
        }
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
#[allow(clippy::items_after_test_module)]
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
    fn raw_strings_format_as_written_and_idempotently() {
        // Closure69-a: raw form preserved in expression
        // and pattern position, multiline content lines
        // verbatim (never reindented or wrapped), comment
        // markers inside raw content are not comments.
        let src = "fn main() -> Int {\n    let p = r\"C:\\tmp\\a.txt\";\n    let q = r#\"say \"hi\" // not a comment\"#;\n    let m = r\"first\nsecond + line, with.dots\nthird\";\n    match p {\n        r\"C:\\tmp\\a.txt\" => println(q),\n        _ => println(m)\n    };\n    return 0;\n}\n";
        let once = fmt(src);
        assert!(once.contains("let p = r\"C:\\tmp\\a.txt\";"), "{once}");
        assert!(
            once.contains("let q = r#\"say \"hi\" // not a comment\"#;"),
            "{once}"
        );
        assert!(
            once.contains("let m = r\"first\nsecond + line, with.dots\nthird\";"),
            "{once}"
        );
        assert!(once.contains("r\"C:\\tmp\\a.txt\" =>"), "{once}");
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
        // Closure23: payload comment stays inside.
        assert!(once.contains("B(Int /* vb */),"), "{once}");
        assert!(once.contains("const K /* kc */: Int = 3;"), "{once}");
        assert!(once.contains("fn f(a /* pa */: Int, b: Int)"), "{once}");
        assert!(once.contains("P { x /* ix */: 1, y: 2 }"), "{once}");
        assert_eq!(fmt(&once), once);
    }

    #[test]
    fn raw_strings_format_as_raw_and_idempotently() {
        // Embedded HTML keeps the raw form; a comment marker
        // inside it is text, and the real trailing comment
        // survives. Re-formatting is byte-identical.
        let src = "fn main()->Int{let h=r#\"<a href=\"x\">// not a comment\n<b>\\n</b>\"#;println(h);return 0;} // tail\n";
        let once = fmt(src);
        assert!(once.contains("r#\"<a href=\"x\">// not a comment"), "{once}");
        assert!(once.contains("<b>\\n</b>\"#;"), "{once}");
        assert!(once.contains("// tail"), "{once}");
        assert_eq!(fmt(&once), once);
        // A plain escaped quote also prints raw; control
        // characters keep escapes.
        let once = fmt("fn main() -> Int { println(\"x\\u{1}y\"); return 0; }\n");
        assert!(once.contains("\\u{1}"), "{once}");
        assert_eq!(fmt(&once), once);
    }

    #[test]
    fn long_raw_string_is_never_wrapped_inside() {
        // A raw string longer than the wrap width whose
        // content looks like a call argument list: wrapping
        // at those commas would insert newlines into the
        // value and corrupt it. The line stays long and
        // formatting is byte-identical on a second pass.
        let src = "fn main() -> Int { let h = r#\"<a title=\"hi>render(alpha, beta, gamma, delta, epsilon, zeta, eta, theta, iota, kappa, lambda)</a>\"#; println(h); return 0; }\n";
        let once = fmt(src);
        assert!(
            once.contains(
                "r#\"<a title=\"hi>render(alpha, beta, gamma, delta, epsilon, zeta, eta, theta, iota, kappa, lambda)</a>\"#;"
            ),
            "{once}"
        );
        assert_eq!(fmt(&once), once);
        // Same for a multi-line raw string: its inner lines
        // are string content, not code, however long and
        // however call-shaped they look.
        let src = "fn main() -> Int { let h = r#\"<a title=\"hi>\nrender(alpha, beta, gamma, delta, epsilon, zeta, eta, theta, iota, kappa, lambda, mu, nu)\n</a>\"#; println(h); return 0; }\n";
        let once = fmt(src);
        assert!(
            once.contains(
                "render(alpha, beta, gamma, delta, epsilon, zeta, eta, theta, iota, kappa, lambda, mu, nu)\n"
            ),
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
        // Closure23: operator-before comment stays put.
        assert!(once.contains("return a /* lhs */ + b;"), "{once}");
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
        assert!(once.contains("fn after(a: Int) /* ret */ -> Int"), "{once}");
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
        assert!(once.contains("Some(/* inner */ v) =>"), "{once}");
        assert!(once.contains("if let Some(/* w */ w) = o"), "{once}");
        assert!(once.contains("var Some(/* z */ z) = o else"), "{once}");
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
        assert!(once.contains("let (a /* first */, b) = p;"), "{once}");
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
    #[test]
    fn pattern_comments_keep_exact_place() {
        // Closure21 stage 9: exact intra-pattern placement.
        let src = "enum Shape { Circle(Int), Rect(Int, Int), Unit }\n\
                   fn classify(s: Shape) -> Int {\n    match s {\n        \
                   Circle(/* r */ r) => { return r; },\n        \
                   Rect(w /* w */, h) => { return w + h; },\n        \
                   Unit => { return 0; }\n    };\n    return 0;\n}\n\
                   fn main() -> Int {\n    let (a /* a */, b) = (1, 2);\n    \
                   match a {\n        1 /* one */ | 2 => { println(b); },\n        \
                   _ => { println(0); }\n    };\n    return 0;\n}\n";
        let once = fmt(src);
        assert!(once.contains("Circle(/* r */ r) =>"), "{once}");
        assert!(once.contains("Rect(w /* w */, h) =>"), "{once}");
        assert!(once.contains("let (a /* a */, b) = (1, 2);"), "{once}");
        assert!(once.contains("1 /* one */ | 2 =>"), "{once}");
        assert_eq!(fmt(&once), once);
    }

    #[test]
    fn type_and_lambda_pipe_comments_keep_exact_place() {
        // Closure21 stage 9: type tails, lambda pipe.
        let src = "fn main() -> Int {\n    \
                   let a: List<Int /* last */> = [1];\n    \
                   let f = |x: Int| /* pipe */ -> Int { return x; };\n    \
                   let g = |x: Int| -> Int /* ret */ { return x; };\n    \
                   println(a[0] + f(1) + g(2));\n    return 0;\n}\n";
        let once = fmt(src);
        assert!(once.contains("List<Int /* last */>"), "{once}");
        assert!(once.contains("|x: Int| /* pipe */ -> Int {"), "{once}");
        assert!(once.contains("|x: Int| -> Int /* ret */ {"), "{once}");
        assert_eq!(fmt(&once), once);
    }

    #[test]
    fn last_sub_expression_comments_keep_exact_place() {
        // Closure21 stage 9: after the last sub-expression.
        let src = "fn main() -> Int {\n    \
                   let total = 1 + 2 /* sum */;\n    \
                   if total > 0 /* positive */ { println(total); }\n    \
                   match total /* scrut */ {\n        \
                   3 => println(3) /* arm */,\n        \
                   _ => { println(0); }\n    };\n    return 0;\n}\n";
        let once = fmt(src);
        assert!(once.contains("let total = 1 + 2 /* sum */;"), "{once}");
        assert!(once.contains("if total > 0 /* positive */ {"), "{once}");
        assert!(once.contains("match total /* scrut */ {"), "{once}");
        assert!(once.contains("println(3) /* arm */,"), "{once}");
        assert_eq!(fmt(&once), once);
    }

    #[test]
    fn long_lines_wrap_beyond_brackets() {
        // Closure21 stage 9: brace lists, dot chains,
        // lambda parameters, trailing line comments; a
        // long block comment is never wrapped.
        let src = "struct Config { alpha_value: Int, beta_value: Int, gamma_value: Int, delta_value: Int, epsilon_value: Int }\n\
                   struct Builder { total: Int }\n\
                   impl Builder {\n    fn add(self: &Self, amount: Int) -> Builder { return Builder { total: self.total + amount }; }\n}\n\
                   fn main() -> Int {\n    \
                   /* A very long block comment mentioning compute(alpha_value, beta_value, gamma_value, delta_value) and more text to pass width */\n    \
                   let config = Config { alpha_value: 100000, beta_value: 200000, gamma_value: 300000, delta_value: 400000, epsilon_value: 500000 };\n    \
                   let built = Builder { total: 0 }.add(1000).add(2000).add(3000).add(4000).add(5000).add(6000).add(7000).add(8000);\n    \
                   let handler = |alpha_parameter: Int, beta_parameter: Int, gamma_parameter: Int, delta_parameter: Int| -> Int alpha_parameter;\n    \
                   println(config.alpha_value + built.total + handler(1, 2, 3, 4));\n    return 0;\n}\n";
        let once = fmt(src);
        assert!(once.contains("let config = Config {\n"), "{once}");
        assert!(once.contains("\n        .add("), "{once}");
        assert!(once.contains("let handler = |\n"), "{once}");
        assert!(
            once.contains("compute(alpha_value, beta_value, gamma_value, delta_value) and more text to pass width */"),
            "{once}"
        );
        for line in once.lines() {
            assert!(
                line.chars().count() <= 100 || line.trim_start().starts_with("/*"),
                "line over width: {line}"
            );
        }
        assert_eq!(fmt(&once), once);
    }
    #[test]
    fn pattern_comments_survive_canonicalization() {
        // Closure22 stage 9: shorthand, re-escaped and
        // re-based literals, inserted tuple comma.
        let src = "struct Point { x: Int, y: Int }\n\
                   fn main() -> Int {\n    \
                   let p = Point { x: 1, y: 2 };\n    \
                   match p {\n        \
                   Point { x: /* before */ x, y: y /* after */ } => { println(x + y); }\n    \
                   };\n    \
                   match \"a\\tb\" {\n        \
                   \"a\\u{0009}b\" /* tab */ | \"z\" => { println(1); },\n        \
                   _ => { println(0); }\n    \
                   };\n    \
                   match 16 {\n        \
                   0x10 /* hex */ | 1_000 => { println(2); },\n        \
                   _ => { println(0); }\n    \
                   };\n    \
                   let (only /* one */) = (7,);\n    \
                   println(only);\n    return 0;\n}\n";
        let once = fmt(src);
        for want in [
            "Point { /* before */ x, y /* after */ } =>",
            "\"a\\tb\" /* tab */ | \"z\" =>",
            "16 /* hex */ | 1000 =>",
            "let (only /* one */,)",
        ] {
            assert!(once.contains(want), "missing {want:?} in:\n{once}");
        }
        assert_eq!(fmt(&once), once);
    }

    #[test]
    fn dropped_paren_comments_print_in_place() {
        // Closure22 stage 9.
        let src = "fn add(a: Int, b: Int) -> Int { return a + b; }\n\
                   fn main() -> Int {\n    \
                   let total = (1 + 2 /* sum */);\n    \
                   let lead = (/* lead */ 10 + 20);\n    \
                   let scaled = (10 + 20 /* tail */) * 2;\n    \
                   let called = (add(5, 6) /* call */);\n    \
                   if (total > 0 /* cond */) { println(total); }\n    \
                   println(lead + scaled + called);\n    return 0;\n}\n";
        let once = fmt(src);
        for want in [
            "let total = (1 + 2 /* sum */);",
            "let lead = (/* lead */ 10 + 20);",
            "let scaled = (10 + 20 /* tail */) * 2;",
            "let called = (add(5, 6) /* call */);",
            "if (total > 0 /* cond */) {",
        ] {
            assert!(once.contains(want), "missing {want:?} in:\n{once}");
        }
        assert_eq!(fmt(&once), once);
    }

    #[test]
    fn class_header_comments_with_parent_args() {
        // Closure22 stage 9 (audit F5): type-parameter
        // claim bounded by the parent, header slots in
        // source order.
        let src = "class Base<T> { value: Int, }\n\
                   trait Named { fn name(self: &Self) -> String; }\n\
                   class Derived<T /* tp */> /* after-tp */ extends /* before-parent */ Base /* before-args */<Int /* arg */> implements /* before-impl */ Named /* after-impl */ { extra: Int, fn name(self: &Self) -> String { return \"d\"; } }\n\
                   fn main() -> Int { println(1); return 0; }\n";
        let once = fmt(src);
        let want = "class Derived<T /* tp */> /* after-tp */ extends /* before-parent */ Base /* before-args */<Int /* arg */> implements /* before-impl */ Named /* after-impl */ {";
        assert!(once.contains(want), "missing {want:?} in:\n{once}");
        assert_eq!(fmt(&once), once);
    }

    #[test]
    fn trait_use_and_where_bound_comments_keep_exact_place() {
        // Closure23 stage 9: generic implemented trait
        // arguments, `where` bound trait names, inline
        // bounds, impl/dyn trait uses, and nested generic
        // trait arguments rendering without corruption.
        let src = "trait Named { fn name(self: &Self) -> String; }\n\
                   trait Sized<T> { fn size(self: &Self) -> Int; }\n\
                   struct Box<T> { v: T }\n\
                   class Crate implements Named, Sized<Int /* impl-arg */> { n: Int, fn name(self: &Self) -> String { return \"c\"; } fn size(self: &Self) -> Int { return self.n; } }\n\
                   class Wrap<T> where T: /* where-before */ Named { value: T, }\n\
                   class Wrap2<T> where T: Sized<Box<Int /* where-arg */>> { value: T, }\n\
                   fn pick<T: /* inline-before */ Named>(v: T) -> Int { return 1; }\n\
                   fn pick2<T>(v: T) -> Int where T: /* fn-where */ Named { return 2; }\n\
                   impl Sized<Box<Int /* impl-use */>> for Box { fn size(self: &Self) -> Int { return 1; } }\n\
                   fn take(x: dyn Sized<Int /* dyn-arg */>) -> Int { return 1; }\n\
                   fn main() -> Int { println(1); return 0; }\n";
        let once = fmt(src);
        for want in [
            "implements Named, Sized<Int /* impl-arg */> {",
            "class Wrap<T: /* where-before */ Named> {",
            "class Wrap2<T: Sized<Box<Int /* where-arg */>>> {",
            "fn pick<T: /* inline-before */ Named>(v: T) -> Int {",
            "fn pick2<T: /* fn-where */ Named>(v: T) -> Int {",
            "impl Sized<Box<Int /* impl-use */>> for Box {",
            "dyn Sized<Int /* dyn-arg */>",
        ] {
            assert!(once.contains(want), "missing {want:?} in:\n{once}");
        }
        assert_eq!(fmt(&once), once);
    }

    #[test]
    fn pipeline_and_modifier_comments_keep_exact_place() {
        // Closure23 round 2: the two closure23-a
        // remainders. The pipeline prints as written
        // instead of desugaring, and a comment between a
        // modifier and the next head token stays in its
        // slot (following its modifier when the order
        // canonicalizes).
        let src = "abstract /* ac */ class Shape {\n    \
                   pub /* pv */ abstract /* am */ fn area(self: &Self) -> Int;\n    \
                   abstract /* ag */ get total /* ga */ -> Int;\n}\n\
                   inline /* inl */ pure /* pur */ fn inc(x: Int) -> Int { return x + 1; }\n\
                   fn add(x: Int, n: Int) -> Int { return x + n; }\n\
                   fn main() -> Int {\n    \
                   let x = 5 /* before */ |> inc() /* after */;\n    \
                   let y = 5 |> /* after-op */ inc;\n    \
                   let z = 5 /* p1 */ |> inc /* p2 */ |> add(10);\n    \
                   let w = (/* grouped */ 5 |> inc()) + 1;\n    \
                   println(x + y + z + w);\n    \
                   return 0;\n}\n";
        let once = fmt(src);
        for want in [
            "abstract /* ac */ class Shape {",
            "pub /* pv */ abstract /* am */ fn area(self: &Self) -> Int;",
            "abstract /* ag */ get total /* ga */ -> Int;",
            "pure /* pur */ inline /* inl */ fn inc(x: Int) -> Int {",
            "let x = 5 /* before */ |> inc() /* after */;",
            "let y = 5 |> /* after-op */ inc;",
            "let z = 5 /* p1 */ |> inc /* p2 */ |> add(10);",
            "let w = (/* grouped */ 5 |> inc()) + 1;",
        ] {
            assert!(once.contains(want), "missing {want:?} in:\n{once}");
        }
        assert_eq!(fmt(&once), once);
    }

    #[test]
    fn postfix_head_and_annotation_comments_keep_exact_place() {
        // Closure23 round 2 audit tails: postfix slots,
        // call/macro/generic/qualified/type heads,
        // annotation interiors, and trait/type-alias
        // annotations that used to be dropped.
        let src = "@derive(/* a1 */ Clone, /* a2 */ Eq /* a3 */)\n\
                   struct Point { x: Int, y: Int /* last */ }\n\
                   @deprecated(\"old trait\")\n\
                   trait OldTrait { fn m(self: &Self) -> Int; }\n\
                   @deprecated(\"old alias\")\n\
                   type OldInt = Int;\n\
                   macro twice(/* lead */ v /* tail */) /* arrow */ => v + v;\n\
                   fn inc(x: Int) -> Int { return x + 1; }\n\
                   fn pick<T>(v: T) -> T { return v; }\n\
                   fn main() -> Int {\n    \
                   let p = Point { x: 3, y: 4 };\n    \
                   let xs = [10, 20];\n    \
                   let a = p /* fb */.x + p. /* fa */ y;\n    \
                   let b = xs /* ib */ [0] + inc /* cp */ (1);\n    \
                   let c = pick /* gb */::<Int>(3) + twice! /* ma */ (2);\n    \
                   let n: Option /* ta */ <Int> = Some(1);\n    \
                   println(a + b + c);\n    \
                   println(1) /* after-call */;\n    \
                   return 0;\n}\n";
        let once = fmt(src);
        for want in [
            "@derive(/* a1 */ Clone, /* a2 */ Eq /* a3 */)",
            "y: Int /* last */,",
            "@deprecated(\"old trait\")\ntrait OldTrait {",
            "@deprecated(\"old alias\")\ntype OldInt = Int;",
            "macro twice(/* lead */ v /* tail */) /* arrow */ => v + v;",
            "let a = p /* fb */.x + p. /* fa */ y;",
            "let b = xs /* ib */[0] + inc /* cp */(1);",
            "let c = pick /* gb */ ::<Int>(3) + twice! /* ma */(2);",
            "let n: Option /* ta */ <Int> = Some(1);",
            "println(1) /* after-call */;",
        ] {
            assert!(once.contains(want), "missing {want:?} in:\n{once}");
        }
        assert_eq!(fmt(&once), once);
    }

    #[test]
    fn pattern_trailing_comma_and_keyword_name_comments() {
        // Closure23 stage 9: dropped trailing commas in
        // patterns align instead of falling back, and
        // keyword-to-name comments stay in place.
        let src = "struct /* sp */ Point { x: Int, y: Int }\n\
                   fn /* ff */ main() -> Int {\n    \
                   let /* ll */ p = Point { x: 1, y: 2 };\n    \
                   match p {\n        \
                   Point { x /* sx */, y, /* sc */ } => { println(x + y); }\n    \
                   };\n    \
                   let (a /* ta */, b, /* tc */) = (1, 2);\n    \
                   println(a + b);\n    \
                   return 0;\n}\n";
        let once = fmt(src);
        for want in [
            "struct /* sp */ Point {",
            "fn /* ff */ main() -> Int {",
            "let /* ll */ p = Point { x: 1, y: 2 };",
            "Point { x /* sx */, y /* sc */ } =>",
            "let (a /* ta */, b /* tc */) = (1, 2);",
        ] {
            assert!(once.contains(want), "missing {want:?} in:\n{once}");
        }
        assert_eq!(fmt(&once), once);
    }
}

/// `Converter$List$Int` -> `Converter<List<Int>>`. A
/// source-preserving parse already stores the display form
/// (closure23 stage 9), which passes through unchanged.
fn trait_use_display(name: &str) -> String {
    // Multiple bounds `A + B` are stored joined with `+`.
    if name.contains('+') {
        return name
            .split('+')
            .map(trait_use_display)
            .collect::<Vec<_>>()
            .join(" + ");
    }
    if name.contains('<') {
        return name.to_string();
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
