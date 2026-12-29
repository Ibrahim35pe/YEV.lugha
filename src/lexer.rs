use crate::ast::{NumSuffix, NumValue};
use crate::diag::{Diagnostic, Span};

#[derive(Clone, Debug, PartialEq)]
pub enum Tok {
    Ident(String),
    Int(i64),
    Float(f64),
    /// Suffixed numeric literal (`42i32`, `1.5f32`) or a
    /// character/byte literal (`'a'`, `b'a'`).
    Num(NumValue),
    /// Magnitude of a signed type's minimum (`128i8`,
    /// `9223372036854775808`): only valid directly after a unary
    /// minus or as a negated pattern bound, where the parser
    /// folds it to the minimum value. Bare use is an error.
    IntMag(i128, NumSuffix),
    Str(String),
    Interp(Vec<InterpPart>),
    // keywords
    Fn,
    Struct,
    Enum,
    Const,
    Let,
    Var,
    If,
    Else,
    While,
    For,
    In,
    Return,
    Break,
    Continue,
    Match,
    Mut,
    Import,
    Loop,
    Impl,
    Type,
    Trait,
    Class,
    Interface,
    Async,
    Await,
    Defer,
    Select,
    Guard,
    True,
    False,
    // punctuation
    LParen,
    RParen,
    LBrace,
    RBrace,
    LBracket,
    RBracket,
    Comma,
    Semi,
    Colon,
    ColonColon,
    Dot,
    DotDot,
    DotDotEq,
    Ellipsis,
    Question,
    QuestionQuestion,
    QuestionDot,
    Pipe,
    PipeGt,
    Caret,
    Tilde,
    Shl,
    Shr,
    PlusEq,
    MinusEq,
    StarEq,
    SlashEq,
    PercentEq,
    AmpEq,
    PipeEq,
    CaretEq,
    ShlEq,
    ShrEq,
    Arrow,
    FatArrow,
    Eq,
    EqEq,
    NotEq,
    Lt,
    Le,
    Gt,
    Ge,
    Plus,
    Minus,
    Star,
    Slash,
    Percent,
    Bang,
    Amp,
    AmpAmp,
    PipePipe,
    Underscore,
    At,
    Eof,
}

impl Tok {
    pub fn describe(&self) -> String {
        match self {
            Tok::Ident(s) => format!("identifier `{s}`"),
            Tok::Int(n) => format!("integer `{n}`"),
            Tok::Float(n) => format!("float `{n}`"),
            Tok::Num(v) => format!("literal `{}`", v.render()),
            Tok::IntMag(n, sfx) => format!("integer `{n}{}`", sfx.text()),
            Tok::Str(_) => "string literal".into(),
            Tok::Eof => "end of file".into(),
            other => format!("`{}`", other.symbol()),
        }
    }
    fn symbol(&self) -> &'static str {
        match self {
            Tok::Fn => "fn",
            Tok::Struct => "struct",
            Tok::Enum => "enum",
            Tok::Const => "const",
            Tok::Let => "let",
            Tok::Var => "var",
            Tok::If => "if",
            Tok::Else => "else",
            Tok::While => "while",
            Tok::For => "for",
            Tok::In => "in",
            Tok::Return => "return",
            Tok::Break => "break",
            Tok::Continue => "continue",
            Tok::Match => "match",
            Tok::Mut => "mut",
            Tok::Import => "import",
            Tok::Loop => "loop",
            Tok::Impl => "impl",
            Tok::Type => "type",
            Tok::Trait => "trait",
            Tok::Class => "class",
            Tok::Interface => "interface",
            Tok::Async => "async",
            Tok::Await => "await",
            Tok::Defer => "defer",
            Tok::Select => "select",
            Tok::Guard => "guard",
            Tok::True => "true",
            Tok::False => "false",
            Tok::LParen => "(",
            Tok::RParen => ")",
            Tok::LBrace => "{",
            Tok::RBrace => "}",
            Tok::LBracket => "[",
            Tok::RBracket => "]",
            Tok::Comma => ",",
            Tok::Semi => ";",
            Tok::Colon => ":",
            Tok::ColonColon => "::",
            Tok::Dot => ".",
            Tok::DotDot => "..",
            Tok::DotDotEq => "..=",
            Tok::Ellipsis => "...",
            Tok::Question => "?",
            Tok::QuestionQuestion => "??",
            Tok::QuestionDot => "?.",
            Tok::Pipe => "|",
            Tok::PipeGt => "|>",
            Tok::Caret => "^",
            Tok::Tilde => "~",
            Tok::Shl => "<<",
            Tok::Shr => ">>",
            Tok::PlusEq => "+=",
            Tok::MinusEq => "-=",
            Tok::StarEq => "*=",
            Tok::SlashEq => "/=",
            Tok::PercentEq => "%=",
            Tok::AmpEq => "&=",
            Tok::PipeEq => "|=",
            Tok::CaretEq => "^=",
            Tok::ShlEq => "<<=",
            Tok::ShrEq => ">>=",
            Tok::Arrow => "->",
            Tok::FatArrow => "=>",
            Tok::Eq => "=",
            Tok::EqEq => "==",
            Tok::NotEq => "!=",
            Tok::Lt => "<",
            Tok::Le => "<=",
            Tok::Gt => ">",
            Tok::Ge => ">=",
            Tok::Plus => "+",
            Tok::Minus => "-",
            Tok::Star => "*",
            Tok::Slash => "/",
            Tok::Percent => "%",
            Tok::Bang => "!",
            Tok::Amp => "&",
            Tok::AmpAmp => "&&",
            Tok::PipePipe => "||",
            Tok::Underscore => "_",
            Tok::At => "@",
            _ => "?",
        }
    }
}

#[derive(Clone, Debug, PartialEq)]
pub enum InterpPart {
    Text(String),
    /// Expression source and the span of its first character, so
    /// diagnostics inside f-strings point at the real location.
    Expr(String, Span),
}

#[derive(Clone, Debug)]
pub struct Token {
    pub tok: Tok,
    pub span: Span,
}

const RESERVED_LATER: &[&str] = &["module", "unsafe", "throws", "try"];

/// Numeric literal suffixes, longest first so `i16` wins over a
/// hypothetical shorter match.
const SUFFIXES: &[(&str, NumSuffix)] = &[
    ("i128", NumSuffix::I128),
    ("u128", NumSuffix::U128),
    ("f16", NumSuffix::F16),
    ("i16", NumSuffix::I16),
    ("i32", NumSuffix::I32),
    ("i64", NumSuffix::I64),
    ("u16", NumSuffix::U16),
    ("u32", NumSuffix::U32),
    ("u64", NumSuffix::U64),
    ("f32", NumSuffix::F32),
    ("f64", NumSuffix::F64),
    ("i8", NumSuffix::I8),
    ("u8", NumSuffix::U8),
];

/// Split a trailing integer suffix off a radix literal's digit
/// run (`FFu8` -> (`FF`, U8)). Suffixes start with `i`/`u`, which
/// are never radix digits, so the split is unambiguous; a run
/// with no valid suffix is returned whole for digit validation.
fn split_radix_suffix(s: &str) -> (&str, Option<NumSuffix>) {
    for (text, sfx) in SUFFIXES {
        if sfx.is_float() {
            continue;
        }
        if let Some(prefix) = s.strip_suffix(text) {
            if !prefix.is_empty()
                && prefix
                    .chars()
                    .all(|c| c.is_ascii_alphanumeric() || c == '_')
                && !prefix.ends_with('_')
            {
                return (prefix, Some(*sfx));
            }
        }
    }
    (s, None)
}

/// Build the token for an integer literal magnitude with an
/// optional suffix, range-checking against the target type.
/// The magnitude of a signed minimum becomes `Tok::IntMag` for
/// the parser to fold after a unary minus.
fn int_token(magnitude: u128, suffix: Option<NumSuffix>, text: &str) -> Result<Tok, String> {
    let sfx = suffix.unwrap_or(NumSuffix::I64);
    let (min, max) = sfx.int_range().expect("integer suffix");
    let max_u = if sfx == NumSuffix::U128 {
        u128::MAX
    } else {
        max as u128
    };
    if magnitude > max_u {
        if min < 0 && magnitude == (-min) as u128 {
            return Ok(Tok::IntMag(magnitude as i128, sfx));
        }
        return Err(format!(
            "integer literal `{text}` is out of range for {}",
            sfx.type_name()
        ));
    }
    let v = magnitude as i128;
    Ok(match sfx {
        NumSuffix::I64 => Tok::Int(v as i64),
        NumSuffix::I8 => Tok::Num(NumValue::Int8(v as i8)),
        NumSuffix::I16 => Tok::Num(NumValue::Int16(v as i16)),
        NumSuffix::I32 => Tok::Num(NumValue::Int32(v as i32)),
        NumSuffix::U8 => Tok::Num(NumValue::Byte(v as u8)),
        NumSuffix::U16 => Tok::Num(NumValue::UInt16(v as u16)),
        NumSuffix::U32 => Tok::Num(NumValue::UInt32(v as u32)),
        NumSuffix::U64 => Tok::Num(NumValue::UInt64(v as u64)),
        NumSuffix::I128 => Tok::Num(NumValue::Int128(v)),
        NumSuffix::U128 => Tok::Num(NumValue::UInt128(magnitude)),
        NumSuffix::F16 | NumSuffix::F32 | NumSuffix::F64 => unreachable!(),
    })
}

/// Parse the `{XXXX}` part of a `\u{...}` escape. `chars[i]` is
/// the character after `u`; on success returns the scalar and
/// the number of characters consumed.
fn parse_unicode_escape(chars: &[char], i: usize) -> Result<(char, usize), String> {
    if i >= chars.len() || chars[i] != '{' {
        return Err("invalid escape sequence `\\u`: write `\\u{1F600}`".into());
    }
    let mut j = i + 1;
    let mut value: u32 = 0;
    let mut digits = 0;
    while j < chars.len() && chars[j] != '}' {
        let Some(d) = chars[j].to_digit(16) else {
            return Err(format!(
                "invalid character `{}` in `\\u{{...}}` escape",
                chars[j]
            ));
        };
        value = value.saturating_mul(16).saturating_add(d);
        digits += 1;
        j += 1;
        if digits > 6 {
            return Err("`\\u{...}` escape has more than 6 hex digits".into());
        }
    }
    if j >= chars.len() {
        return Err("unterminated `\\u{...}` escape".into());
    }
    if digits == 0 {
        return Err("`\\u{}` escape has no hex digits".into());
    }
    match char::from_u32(value) {
        Some(c) => Ok((c, j + 1 - i)),
        None => Err(format!(
            "`\\u{{{value:x}}}` is not a valid Unicode scalar value"
        )),
    }
}

/// Closure69-a: hash count if `chars[start..]` opens a raw
/// string (`r`, then hashes, then `"`), else `None`. The
/// `r` must touch the delimiter, so `r` alone and names
/// like `read` stay identifiers.
pub(crate) fn raw_string_hashes(chars: &[char], start: usize) -> Option<usize> {
    if chars.get(start) != Some(&'r') {
        return None;
    }
    let mut i = start + 1;
    let mut hashes = 0usize;
    while chars.get(i) == Some(&'#') {
        hashes += 1;
        i += 1;
    }
    if chars.get(i) == Some(&'"') {
        Some(hashes)
    } else {
        None
    }
}

/// Offset just past the closing delimiter of the raw
/// string opening at `chars[start]` (`r`), or `None` when
/// it does not open one or is unterminated. The literal
/// ends at the first `"` followed by at least the opening
/// number of `#`s; exactly that many are consumed, so a
/// further `#` is a separate (invalid) character.
pub(crate) fn raw_string_end(chars: &[char], start: usize) -> Option<usize> {
    let hashes = raw_string_hashes(chars, start)?;
    let mut i = start + 1 + hashes + 1;
    while i < chars.len() {
        if chars[i] == '"' {
            let mut k = 0usize;
            while chars.get(i + 1 + k) == Some(&'#') {
                k += 1;
            }
            if k >= hashes {
                return Some(i + 1 + hashes);
            }
        }
        i += 1;
    }
    None
}

pub fn lex(src: &str) -> Result<Vec<Token>, Vec<Diagnostic>> {
    let chars: Vec<char> = src.chars().collect();
    let mut i = 0usize;
    let mut line = 1usize;
    let mut col = 1usize;
    let mut out = Vec::new();
    let mut errors = Vec::new();

    macro_rules! adv {
        () => {{
            let c = chars[i];
            i += 1;
            if c == '\n' {
                line += 1;
                col = 1;
            } else {
                col += 1;
            }
            c
        }};
    }

    while i < chars.len() {
        let c = chars[i];
        let span = Span::new(line, col);
        // A UTF-8 BOM (U+FEFF) at the start of the file, as
        // written by some editors, is not part of the program.
        if i == 0 && c == '\u{feff}' {
            i += 1;
            continue;
        }
        if c.is_whitespace() {
            adv!();
            continue;
        }
        // comments
        if c == '/' && i + 1 < chars.len() && chars[i + 1] == '/' {
            while i < chars.len() && chars[i] != '\n' {
                adv!();
            }
            continue;
        }
        if c == '/' && i + 1 < chars.len() && chars[i + 1] == '*' {
            // Closure53-a: block comments nest, so commenting
            // out a region that itself contains a block
            // comment works (`/* outer /* inner */ code */`
            // used to end at the inner `*/` and then fail on
            // the trailing `*/`).
            adv!();
            adv!();
            let mut depth = 1usize;
            while i < chars.len() && depth > 0 {
                if chars[i] == '/' && i + 1 < chars.len() && chars[i + 1] == '*' {
                    depth += 1;
                    adv!();
                    adv!();
                } else if chars[i] == '*' && i + 1 < chars.len() && chars[i + 1] == '/' {
                    depth -= 1;
                    adv!();
                    adv!();
                } else {
                    adv!();
                }
            }
            if depth > 0 {
                errors.push(Diagnostic::new(span, "E001", "unterminated block comment"));
            }
            continue;
        }
        // Closure69-a: raw string literals r"..." /
        // r#"..."# / r##"..."##. Every character is literal
        // (no escape processing, no interpolation), quotes
        // are allowed when the hash delimiters protect
        // them, and newlines may appear as written (CRLF
        // normalizes to one LF). The token is a plain
        // Tok::Str, so a raw literal is a String everywhere
        // a string literal is allowed (expression, pattern,
        // annotation argument, import path, const,
        // default argument) with no parser/checker/codegen
        // change. Raw interpolated strings are not
        // supported: rf"..." / fr"..." / f#"..."# get a
        // targeted diagnostic instead of a parse error.
        if ((c == 'r' && chars.get(i + 1) == Some(&'f'))
            || (c == 'f' && chars.get(i + 1) == Some(&'r')))
            && matches!(chars.get(i + 2), Some('"') | Some('#'))
        {
            errors.push(Diagnostic::new(
                    span,
                    "E001",
                    "raw interpolated strings (rf\"...\" / fr\"...\") are not supported; use f\"...\" with escapes, or r\"...\" concatenated with to_string(...)",
                ));
            // Consume the would-be literal so one bad
            // literal produces one diagnostic.
            adv!();
            adv!();
            let mut hashes = 0usize;
            while chars.get(i) == Some(&'#') {
                hashes += 1;
                adv!();
            }
            if chars.get(i) == Some(&'"') {
                adv!();
                while i < chars.len() {
                    if chars[i] == '"' {
                        let mut k = 0usize;
                        while chars.get(i + 1 + k) == Some(&'#') {
                            k += 1;
                        }
                        if k >= hashes {
                            adv!();
                            for _ in 0..hashes {
                                adv!();
                            }
                            break;
                        }
                    }
                    adv!();
                }
            }
            continue;
        }
        if c == 'f' && chars.get(i + 1) == Some(&'#') {
            errors.push(Diagnostic::new(
                span,
                "E001",
                "interpolated strings do not take `#` delimiters; write f\"...\" (raw interpolated strings are not supported)",
            ));
            adv!();
            let mut hashes = 0usize;
            while chars.get(i) == Some(&'#') {
                hashes += 1;
                adv!();
            }
            if chars.get(i) == Some(&'"') {
                adv!();
                while i < chars.len() {
                    if chars[i] == '"' {
                        let mut k = 0usize;
                        while chars.get(i + 1 + k) == Some(&'#') {
                            k += 1;
                        }
                        if k >= hashes {
                            adv!();
                            for _ in 0..hashes {
                                adv!();
                            }
                            break;
                        }
                    }
                    adv!();
                }
            }
            continue;
        }
        if c == 'r' && matches!(chars.get(i + 1), Some('"') | Some('#')) {
            match raw_string_hashes(&chars, i) {
                None => {
                    errors.push(Diagnostic::new(
                        span,
                        "E001",
                        "a raw string delimiter is `r`, optional `#`s, then `\"` with no space (e.g. r#\"...\"#)",
                    ));
                    adv!();
                    while chars.get(i) == Some(&'#') {
                        adv!();
                    }
                }
                Some(hashes) => match raw_string_end(&chars, i) {
                    None => {
                        errors.push(Diagnostic::new(
                            span,
                            "E001",
                            format!(
                                "unterminated raw string literal: expected closing `\"{}`",
                                "#".repeat(hashes)
                            ),
                        ));
                        while i < chars.len() {
                            adv!();
                        }
                    }
                    Some(end) => {
                        let body = &chars[i + 1 + hashes + 1..end - 1 - hashes];
                        let mut s = String::new();
                        let mut j = 0usize;
                        while j < body.len() {
                            if body[j] == '\r' && body.get(j + 1) == Some(&'\n') {
                                s.push('\n');
                                j += 2;
                            } else {
                                s.push(body[j]);
                                j += 1;
                            }
                        }
                        while i < end {
                            adv!();
                        }
                        out.push(Token {
                            tok: Tok::Str(s),
                            span,
                        });
                    }
                },
            }
            continue;
        }
        // interpolated string f"...{expr}..."
        if c == 'f' && i + 1 < chars.len() && chars[i + 1] == '"' {
            adv!();
            adv!();
            let mut parts: Vec<InterpPart> = Vec::new();
            let mut text = String::new();
            let mut closed = false;
            while i < chars.len() {
                let ch = chars[i];
                if ch == '"' {
                    adv!();
                    closed = true;
                    break;
                }
                if ch == '\n' {
                    break;
                }
                if ch == '{' {
                    if i + 1 < chars.len() && chars[i + 1] == '{' {
                        adv!();
                        adv!();
                        text.push('{');
                        continue;
                    }
                    if !text.is_empty() {
                        parts.push(InterpPart::Text(std::mem::take(&mut text)));
                    }
                    adv!();
                    let expr_span = Span::new(line, col);
                    let mut depth = 1usize;
                    let mut expr_src = String::new();
                    // Closure50-a: braces inside a string, a
                    // character/byte literal (`'}'`, `'"'`,
                    // `'\u{7d}'`) or a comment (`/* } */`) in
                    // the hole are not hole delimiters. The old
                    // scanner tracked only strings, so those
                    // valid holes died as "unterminated
                    // interpolated string". YEV has no lifetime
                    // syntax, so `'` in code always opens a
                    // character literal.
                    let mut in_str = false;
                    let mut in_char = false;
                    // Closure53-a: nested, like the main lexer.
                    let mut in_block_comment_depth = 0usize;
                    let mut in_line_comment = false;
                    while i < chars.len() && depth > 0 {
                        let e = chars[i];
                        if in_str || in_char {
                            expr_src.push(adv!());
                            if e == '\\' && i < chars.len() {
                                expr_src.push(adv!());
                            } else if in_str && e == '"' {
                                in_str = false;
                            } else if in_char && e == '\'' {
                                in_char = false;
                            }
                            continue;
                        }
                        if in_block_comment_depth > 0 {
                            if e == '/' && i + 1 < chars.len() && chars[i + 1] == '*' {
                                in_block_comment_depth += 1;
                                expr_src.push(adv!());
                                expr_src.push(adv!());
                            } else if e == '*' && i + 1 < chars.len() && chars[i + 1] == '/' {
                                in_block_comment_depth -= 1;
                                expr_src.push(adv!());
                                expr_src.push(adv!());
                            } else {
                                expr_src.push(adv!());
                            }
                            continue;
                        }
                        if in_line_comment {
                            if e == '\n' {
                                in_line_comment = false;
                            }
                            expr_src.push(adv!());
                            continue;
                        }
                        if e == 'r' {
                            // Closure69-a: a raw literal in
                            // the hole (`f"{r#"}"#}"`):
                            // braces and quotes inside it
                            // are text, not hole delimiters.
                            if let Some(end) = raw_string_end(&chars, i) {
                                while i < end {
                                    expr_src.push(adv!());
                                }
                                continue;
                            }
                        }
                        if e == '"' {
                            in_str = true;
                        } else if e == '\'' {
                            in_char = true;
                        } else if e == '/' && i + 1 < chars.len() && chars[i + 1] == '*' {
                            in_block_comment_depth = 1;
                        } else if e == '/' && i + 1 < chars.len() && chars[i + 1] == '/' {
                            in_line_comment = true;
                        }
                        if e == '{' {
                            depth += 1;
                        }
                        if e == '}' {
                            depth -= 1;
                            if depth == 0 {
                                adv!();
                                break;
                            }
                        }
                        expr_src.push(adv!());
                    }
                    if depth > 0 {
                        errors.push(Diagnostic::new(
                            span,
                            "E001",
                            "unterminated f-string expression",
                        ));
                    }
                    parts.push(InterpPart::Expr(expr_src, expr_span));
                    continue;
                }
                if ch == '}' && i + 1 < chars.len() && chars[i + 1] == '}' {
                    adv!();
                    adv!();
                    text.push('}');
                    continue;
                }
                if ch == '\\' {
                    adv!();
                    if i >= chars.len() {
                        break;
                    }
                    let e = adv!();
                    match e {
                        '"' => text.push('"'),
                        '\\' => text.push('\\'),
                        'n' => text.push('\n'),
                        't' => text.push('\t'),
                        'r' => text.push('\r'),
                        '0' => text.push('\0'),
                        'u' => match parse_unicode_escape(&chars, i) {
                            Ok((ch, used)) => {
                                for _ in 0..used {
                                    adv!();
                                }
                                text.push(ch);
                            }
                            Err(msg) => errors.push(Diagnostic::new(span, "E001", msg)),
                        },
                        other => errors.push(Diagnostic::new(
                            span,
                            "E001",
                            format!("invalid escape sequence `\\{other}`"),
                        )),
                    }
                    continue;
                }
                text.push(adv!());
            }
            if !closed {
                errors.push(Diagnostic::new(
                    span,
                    "E001",
                    "unterminated interpolated string",
                ));
            } else {
                if !text.is_empty() || parts.is_empty() {
                    parts.push(InterpPart::Text(text));
                }
                out.push(Token {
                    tok: Tok::Interp(parts),
                    span,
                });
            }
            continue;
        }
        // character and byte literals: 'a', '\n', '\u{1F600}', b'a', b'\x41'
        if c == '\'' || (c == 'b' && i + 1 < chars.len() && chars[i + 1] == '\'') {
            let is_byte = c == 'b';
            if is_byte {
                adv!();
            }
            adv!(); // opening '
            let kind = if is_byte { "byte" } else { "character" };
            let mut value: Option<NumValue> = None;
            let mut bad = false;
            if i >= chars.len() || chars[i] == '\n' {
                errors.push(Diagnostic::new(
                    span,
                    "E001",
                    format!("unterminated {kind} literal"),
                ));
                bad = true;
            } else if chars[i] == '\'' {
                adv!();
                errors.push(Diagnostic::new(
                    span,
                    "E001",
                    format!("empty {kind} literal"),
                ));
                bad = true;
            } else if chars[i] == '\\' {
                adv!();
                if i >= chars.len() {
                    errors.push(Diagnostic::new(
                        span,
                        "E001",
                        format!("unterminated {kind} literal"),
                    ));
                    bad = true;
                } else {
                    let e = adv!();
                    let simple = match e {
                        'n' => Some('\n'),
                        't' => Some('\t'),
                        'r' => Some('\r'),
                        '0' => Some('\0'),
                        '\\' => Some('\\'),
                        '\'' => Some('\''),
                        '"' => Some('"'),
                        _ => None,
                    };
                    if let Some(ch) = simple {
                        value = Some(if is_byte {
                            NumValue::Byte(ch as u8)
                        } else {
                            NumValue::Char(ch)
                        });
                    } else if e == 'u' && !is_byte {
                        match parse_unicode_escape(&chars, i) {
                            Ok((ch, used)) => {
                                for _ in 0..used {
                                    adv!();
                                }
                                value = Some(NumValue::Char(ch));
                            }
                            Err(msg) => {
                                errors.push(Diagnostic::new(span, "E001", msg));
                                bad = true;
                            }
                        }
                    } else if e == 'x' && is_byte {
                        let hex: String = chars[i..usize::min(i + 2, chars.len())].iter().collect();
                        if hex.len() == 2 && hex.chars().all(|h| h.is_ascii_hexdigit()) {
                            adv!();
                            adv!();
                            value = Some(NumValue::Byte(
                                u8::from_str_radix(&hex, 16).expect("2 hex digits"),
                            ));
                        } else {
                            errors.push(Diagnostic::new(
                                span,
                                "E001",
                                "byte literal `\\x` escape needs exactly 2 hex digits, e.g. `b'\\x41'`",
                            ));
                            bad = true;
                        }
                    } else {
                        errors.push(Diagnostic::new(
                            span,
                            "E001",
                            format!("invalid escape sequence `\\{e}` in {kind} literal"),
                        ));
                        bad = true;
                    }
                }
            } else {
                let ch = adv!();
                if is_byte && !ch.is_ascii() {
                    errors.push(Diagnostic::new(
                        span,
                        "E001",
                        format!(
                            "byte literal must be ASCII; use a character literal `'{ch}'` for Unicode"
                        ),
                    ));
                    bad = true;
                } else {
                    value = Some(if is_byte {
                        NumValue::Byte(ch as u8)
                    } else {
                        NumValue::Char(ch)
                    });
                }
            }
            if bad {
                // Consume the rest of the literal so one bad
                // literal produces one diagnostic.
                while i < chars.len() && chars[i] != '\'' && chars[i] != '\n' {
                    adv!();
                }
                if i < chars.len() && chars[i] == '\'' {
                    adv!();
                }
            } else if i < chars.len() && chars[i] == '\'' {
                adv!();
                if let Some(v) = value {
                    out.push(Token {
                        tok: Tok::Num(v),
                        span,
                    });
                }
            } else {
                // Consume up to the closing quote so one bad
                // literal produces one diagnostic.
                while i < chars.len() && chars[i] != '\'' && chars[i] != '\n' {
                    adv!();
                }
                if i < chars.len() && chars[i] == '\'' {
                    adv!();
                }
                errors.push(Diagnostic::new(
                    span,
                    "E001",
                    format!("{kind} literal must contain exactly one character"),
                ));
            }
            continue;
        }
        // identifiers / keywords
        if c.is_alphabetic() || c == '_' {
            let mut s = String::new();
            while i < chars.len() && (chars[i].is_alphanumeric() || chars[i] == '_') {
                s.push(adv!());
            }
            if s == "_" {
                out.push(Token {
                    tok: Tok::Underscore,
                    span,
                });
                continue;
            }
            if RESERVED_LATER.contains(&s.as_str()) {
                errors.push(Diagnostic::new(
                    span,
                    "E001",
                    format!("`{s}` is reserved for a later YEV version"),
                ));
                continue;
            }
            let tok = match s.as_str() {
                "fn" => Tok::Fn,
                "struct" => Tok::Struct,
                "enum" => Tok::Enum,
                "const" => Tok::Const,
                "let" => Tok::Let,
                "var" => Tok::Var,
                "if" => Tok::If,
                "else" => Tok::Else,
                "while" => Tok::While,
                "for" => Tok::For,
                "in" => Tok::In,
                "return" => Tok::Return,
                "break" => Tok::Break,
                "continue" => Tok::Continue,
                "match" => Tok::Match,
                "mut" => Tok::Mut,
                "import" => Tok::Import,
                "loop" => Tok::Loop,
                "impl" => Tok::Impl,
                "type" => Tok::Type,
                "trait" => Tok::Trait,
                "class" => Tok::Class,
                "interface" => Tok::Interface,
                "async" => Tok::Async,
                "await" => Tok::Await,
                "defer" => Tok::Defer,
                "select" => Tok::Select,
                "guard" => Tok::Guard,
                "true" => Tok::True,
                "false" => Tok::False,
                _ => Tok::Ident(s),
            };
            out.push(Token { tok, span });
            continue;
        }
        // numbers
        if c.is_ascii_digit() {
            let mut s = String::new();
            let mut is_float = false;
            if c == '0' && i + 1 < chars.len() && matches!(chars[i + 1], 'x' | 'b' | 'o') {
                let (radix, kind, prefix) = match chars[i + 1] {
                    'x' => (16, "hexadecimal", "0x"),
                    'b' => (2, "binary", "0b"),
                    _ => (8, "octal", "0o"),
                };
                adv!();
                adv!();
                while i < chars.len() && (chars[i].is_alphanumeric() || chars[i] == '_') {
                    s.push(adv!());
                }
                let (digits, suffix) = split_radix_suffix(&s);
                let cleaned: String = digits.chars().filter(|&ch| ch != '_').collect();
                if cleaned.is_empty() {
                    errors.push(Diagnostic::new(
                        span,
                        "E001",
                        format!("{kind} literal `{prefix}` has no digits"),
                    ));
                } else if let Some(bad) = cleaned.chars().find(|ch| !ch.is_digit(radix)) {
                    errors.push(Diagnostic::new(
                        span,
                        "E001",
                        format!("invalid digit `{bad}` in {kind} literal `{prefix}{s}`"),
                    ));
                } else {
                    match u128::from_str_radix(&cleaned, radix) {
                        Ok(n) => match int_token(n, suffix, &format!("{prefix}{s}")) {
                            Ok(tok) => out.push(Token { tok, span }),
                            Err(msg) => errors.push(Diagnostic::new(span, "E001", msg)),
                        },
                        Err(_) => errors.push(Diagnostic::new(
                            span,
                            "E001",
                            format!(
                                "{kind} literal `{prefix}{s}` is out of range for {}",
                                suffix.map(|x| x.type_name()).unwrap_or("Int")
                            ),
                        )),
                    }
                }
                continue;
            }
            while i < chars.len() && (chars[i].is_ascii_digit() || chars[i] == '_') {
                s.push(adv!());
            }
            // fraction, but not `1..11` range
            if i < chars.len()
                && chars[i] == '.'
                && i + 1 < chars.len()
                && chars[i + 1].is_ascii_digit()
            {
                is_float = true;
                s.push(adv!());
                while i < chars.len() && (chars[i].is_ascii_digit() || chars[i] == '_') {
                    s.push(adv!());
                }
            }
            // exponent: 1e3, 1.5e-2, 2E+6 (only when digits follow,
            // so `1 else` and a variable named `e2` stay separate)
            if i < chars.len() && (chars[i] == 'e' || chars[i] == 'E') {
                let mut j = i + 1;
                if j < chars.len() && (chars[j] == '+' || chars[j] == '-') {
                    j += 1;
                }
                if j < chars.len() && chars[j].is_ascii_digit() {
                    is_float = true;
                    s.push(adv!()); // e/E
                    if i < chars.len() && (chars[i] == '+' || chars[i] == '-') {
                        s.push(adv!());
                    }
                    while i < chars.len() && (chars[i].is_ascii_digit() || chars[i] == '_') {
                        s.push(adv!());
                    }
                }
            }
            // type suffix: 42i32, 255u8, 1.5f32, 1f32
            let mut suffix: Option<NumSuffix> = None;
            if i < chars.len() && chars[i].is_alphabetic() {
                let rest: String = chars[i..usize::min(i + 8, chars.len())].iter().collect();
                let mut matched: Option<(&str, NumSuffix)> = None;
                for (text, sfx) in SUFFIXES {
                    if rest.starts_with(text) {
                        let after = i + text.len();
                        if after >= chars.len()
                            || !(chars[after].is_alphanumeric() || chars[after] == '_')
                        {
                            matched = Some((text, *sfx));
                            break;
                        }
                    }
                }
                match matched {
                    Some((text, sfx)) => {
                        for _ in 0..text.len() {
                            adv!();
                        }
                        suffix = Some(sfx);
                    }
                    None => {
                        let mut bad = String::new();
                        while i < chars.len() && (chars[i].is_alphanumeric() || chars[i] == '_') {
                            bad.push(adv!());
                        }
                        errors.push(Diagnostic::new(
                            span,
                            "E001",
                            format!(
                                "invalid suffix `{bad}` on numeric literal `{s}`; use i8/i16/i32/i64/i128/u8/u16/u32/u64/u128/f16/f32/f64"
                            ),
                        ));
                        continue;
                    }
                }
            }
            let cleaned: String = s.chars().filter(|&ch| ch != '_').collect();
            let shown = match suffix {
                Some(sfx) => format!("{s}{}", sfx.text()),
                None => s.clone(),
            };
            match suffix {
                Some(sfx) if sfx.is_float() => {
                    // `1f32` / `1e3f64`: an integer-form literal
                    // with a float suffix is a float literal.
                    if sfx == NumSuffix::F16 {
                        // Closure64-a: round the decimal
                        // text directly to binary16; via
                        // f64 it double-rounds at midpoints
                        // (and tiny values in (2^-25, 2^-24)
                        // became zero instead of the
                        // smallest subnormal).
                        match crate::ast::decimal_to_f16_bits(&cleaned) {
                            Some(bits) if bits & 0x7c00 != 0x7c00 => out.push(Token {
                                tok: Tok::Num(NumValue::Float16(bits)),
                                span,
                            }),
                            Some(_) => errors.push(Diagnostic::new(
                                span,
                                "E001",
                                format!("float literal `{shown}` is out of range for Float16"),
                            )),
                            None => errors.push(Diagnostic::new(
                                span,
                                "E001",
                                format!("invalid float literal `{shown}`"),
                            )),
                        }
                    } else if sfx == NumSuffix::F32 {
                        match cleaned.parse::<f32>() {
                            Ok(n) if n.is_finite() => out.push(Token {
                                tok: Tok::Num(NumValue::Float32(n)),
                                span,
                            }),
                            Ok(_) => errors.push(Diagnostic::new(
                                span,
                                "E001",
                                format!("float literal `{shown}` is out of range for Float32"),
                            )),
                            Err(_) => errors.push(Diagnostic::new(
                                span,
                                "E001",
                                format!("invalid float literal `{shown}`"),
                            )),
                        }
                    } else {
                        match cleaned.parse::<f64>() {
                            Ok(n) if n.is_finite() => out.push(Token {
                                tok: Tok::Float(n),
                                span,
                            }),
                            Ok(_) => errors.push(Diagnostic::new(
                                span,
                                "E001",
                                format!("float literal `{shown}` is out of range for Float"),
                            )),
                            Err(_) => errors.push(Diagnostic::new(
                                span,
                                "E001",
                                format!("invalid float literal `{shown}`"),
                            )),
                        }
                    }
                }
                Some(sfx) if is_float => {
                    errors.push(Diagnostic::new(
                        span,
                        "E001",
                        format!(
                            "integer suffix `{}` on float literal `{shown}`; use f32/f64 or drop the fraction",
                            sfx.text()
                        ),
                    ));
                }
                _ if is_float => match cleaned.parse::<f64>() {
                    Ok(n) if n.is_finite() => out.push(Token {
                        tok: Tok::Float(n),
                        span,
                    }),
                    Ok(_) => errors.push(Diagnostic::new(
                        span,
                        "E001",
                        format!("float literal `{shown}` is out of range for Float"),
                    )),
                    Err(_) => errors.push(Diagnostic::new(
                        span,
                        "E001",
                        format!("invalid float literal `{shown}`"),
                    )),
                },
                _ => match cleaned.parse::<u128>() {
                    Ok(n) => match int_token(n, suffix, &shown) {
                        Ok(tok) => out.push(Token { tok, span }),
                        Err(msg) => errors.push(Diagnostic::new(span, "E001", msg)),
                    },
                    Err(_) => errors.push(Diagnostic::new(
                        span,
                        "E001",
                        format!(
                            "integer literal `{shown}` is out of range for {}",
                            suffix.map(|x| x.type_name()).unwrap_or("Int")
                        ),
                    )),
                },
            }
            continue;
        }
        // strings
        if c == '"' {
            adv!();
            let mut s = String::new();
            let mut closed = false;
            while i < chars.len() {
                let ch = chars[i];
                if ch == '"' {
                    adv!();
                    closed = true;
                    break;
                }
                if ch == '\n' {
                    break;
                }
                if ch == '\\' {
                    adv!();
                    if i >= chars.len() {
                        break;
                    }
                    let e = adv!();
                    match e {
                        '"' => s.push('"'),
                        '\\' => s.push('\\'),
                        'n' => s.push('\n'),
                        't' => s.push('\t'),
                        'r' => s.push('\r'),
                        '0' => s.push('\0'),
                        'u' => match parse_unicode_escape(&chars, i) {
                            Ok((ch, used)) => {
                                for _ in 0..used {
                                    adv!();
                                }
                                s.push(ch);
                            }
                            Err(msg) => errors.push(Diagnostic::new(span, "E001", msg)),
                        },
                        other => errors.push(Diagnostic::new(
                            span,
                            "E001",
                            format!("invalid escape sequence `\\{other}`"),
                        )),
                    }
                    continue;
                }
                s.push(adv!());
            }
            if !closed {
                errors.push(Diagnostic::new(span, "E001", "unterminated string literal"));
            } else {
                out.push(Token {
                    tok: Tok::Str(s),
                    span,
                });
            }
            continue;
        }
        // punctuation (three-char, then two-char)
        // Closure17-e: `<<=`/`>>=` compound assignment.
        let three: String = chars[i..usize::min(i + 3, chars.len())].iter().collect();
        if three == "<<=" || three == ">>=" {
            adv!();
            adv!();
            adv!();
            out.push(Token {
                tok: if three == "<<=" {
                    Tok::ShlEq
                } else {
                    Tok::ShrEq
                },
                span,
            });
            continue;
        }
        if three == "..." {
            adv!();
            adv!();
            adv!();
            out.push(Token {
                tok: Tok::Ellipsis,
                span,
            });
            continue;
        }
        if chars[i..usize::min(i + 3, chars.len())]
            .iter()
            .collect::<String>()
            == "..="
        {
            adv!();
            adv!();
            adv!();
            out.push(Token {
                tok: Tok::DotDotEq,
                span,
            });
            continue;
        }
        let two: String = chars[i..usize::min(i + 2, chars.len())].iter().collect();
        let two_tok = match two.as_str() {
            "::" => Some(Tok::ColonColon),
            ".." => Some(Tok::DotDot),
            "??" => Some(Tok::QuestionQuestion),
            "?." => Some(Tok::QuestionDot),
            "->" => Some(Tok::Arrow),
            "=>" => Some(Tok::FatArrow),
            "==" => Some(Tok::EqEq),
            "!=" => Some(Tok::NotEq),
            "<=" => Some(Tok::Le),
            ">=" => Some(Tok::Ge),
            "&&" => Some(Tok::AmpAmp),
            "||" => Some(Tok::PipePipe),
            "|>" => Some(Tok::PipeGt),
            "<<" => Some(Tok::Shl),
            ">>" => Some(Tok::Shr),
            "+=" => Some(Tok::PlusEq),
            "-=" => Some(Tok::MinusEq),
            "*=" => Some(Tok::StarEq),
            "/=" => Some(Tok::SlashEq),
            "%=" => Some(Tok::PercentEq),
            "&=" => Some(Tok::AmpEq),
            "|=" => Some(Tok::PipeEq),
            "^=" => Some(Tok::CaretEq),
            _ => None,
        };
        if let Some(tok) = two_tok {
            adv!();
            adv!();
            out.push(Token { tok, span });
            continue;
        }
        let one_tok = match c {
            '(' => Some(Tok::LParen),
            ')' => Some(Tok::RParen),
            '{' => Some(Tok::LBrace),
            '}' => Some(Tok::RBrace),
            '[' => Some(Tok::LBracket),
            ']' => Some(Tok::RBracket),
            ',' => Some(Tok::Comma),
            ';' => Some(Tok::Semi),
            ':' => Some(Tok::Colon),
            '.' => Some(Tok::Dot),
            '=' => Some(Tok::Eq),
            '<' => Some(Tok::Lt),
            '>' => Some(Tok::Gt),
            '+' => Some(Tok::Plus),
            '-' => Some(Tok::Minus),
            '*' => Some(Tok::Star),
            '/' => Some(Tok::Slash),
            '%' => Some(Tok::Percent),
            '!' => Some(Tok::Bang),
            '&' => Some(Tok::Amp),
            '?' => Some(Tok::Question),
            '|' => Some(Tok::Pipe),
            '@' => Some(Tok::At),
            '^' => Some(Tok::Caret),
            '~' => Some(Tok::Tilde),
            _ => None,
        };
        match one_tok {
            Some(tok) => {
                adv!();
                out.push(Token { tok, span });
            }
            None => {
                errors.push(Diagnostic::new(
                    span,
                    "E001",
                    if c == '#' {
                        "invalid character `#`: `#` only appears in raw string delimiters such as r#\"...\"#"
                            .to_string()
                    } else {
                        format!("invalid character `{c}`")
                    },
                ));
                adv!();
            }
        }
    }
    out.push(Token {
        tok: Tok::Eof,
        span: Span::new(line, col),
    });
    if errors.is_empty() {
        Ok(out)
    } else {
        Err(errors)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn lexes_range_without_float() {
        let toks = lex("for i in 1..11 { }").unwrap();
        assert!(toks.iter().any(|t| t.tok == Tok::DotDot));
        assert!(toks.iter().any(|t| t.tok == Tok::Int(11)));
    }

    #[test]
    fn lexes_async_defer_select_guard_keywords() {
        let toks = lex("async await defer select guard").unwrap();
        assert_eq!(toks[0].tok, Tok::Async);
        assert_eq!(toks[1].tok, Tok::Await);
        assert_eq!(toks[2].tok, Tok::Defer);
        assert_eq!(toks[3].tok, Tok::Select);
        assert_eq!(toks[4].tok, Tok::Guard);
    }

    #[test]
    fn lexes_at_for_annotations() {
        let toks = lex("@deprecated fn f() -> Int { return 1; }").unwrap();
        assert_eq!(toks[0].tok, Tok::At);
    }

    #[test]
    fn utf8_bom_at_file_start_is_skipped() {
        // closure38-d: editors that write a BOM must not
        // make the first token an E001 invalid character.
        let toks = lex("\u{feff}fn main() -> Int { return 0; }").unwrap();
        assert_eq!(toks[0].tok, Tok::Fn);
        assert_eq!(toks[0].span.col, 1);
    }

    #[test]
    fn raw_string_literals() {
        // Closure69-a: no escape processing, hash
        // delimiters protect quotes, newlines as written.
        let toks = lex(r####"r"a\nb" r#"say "hi""# r##"a "# b"##"####).unwrap();
        assert_eq!(toks[0].tok, Tok::Str("a\\nb".into()));
        assert_eq!(toks[1].tok, Tok::Str("say \"hi\"".into()));
        assert_eq!(toks[2].tok, Tok::Str("a \"# b".into()));
        let toks = lex("r\"one\ntwo\" r\"\" r#\"\"#").unwrap();
        assert_eq!(toks[0].tok, Tok::Str("one\ntwo".into()));
        assert_eq!(toks[1].tok, Tok::Str(String::new()));
        assert_eq!(toks[2].tok, Tok::Str(String::new()));
        // CRLF inside a raw literal normalizes to LF; a
        // lone CR is kept.
        let toks = lex("r\"one\r\ntwo\rthree\"").unwrap();
        assert_eq!(toks[0].tok, Tok::Str("one\ntwo\rthree".into()));
        // `r` alone and names starting with r/f stay
        // identifiers; a raw literal in an f-string hole
        // does not end the hole at its braces/quotes.
        let toks = lex("r read f for").unwrap();
        assert_eq!(toks[0].tok, Tok::Ident("r".into()));
        assert_eq!(toks[1].tok, Tok::Ident("read".into()));
        let toks = lex("f\"{r#\"}\"#}\"").unwrap();
        assert!(matches!(toks[0].tok, Tok::Interp(_)));
        for (src, needle) in [
            ("r\"abc", "unterminated raw string"),
            ("r#\"abc\"", "expected closing `\"#`"),
            ("r##\"abc\"#", "expected closing `\"##`"),
            ("r#x", "raw string delimiter"),
            ("rf\"a\"", "raw interpolated strings"),
            ("fr\"a\"", "raw interpolated strings"),
            ("f#\"a\"#", "do not take `#` delimiters"),
            ("r#\"a\"##", "invalid character `#`"),
        ] {
            let err = lex(src).unwrap_err();
            assert_eq!(err[0].code, "E001", "{src}");
            assert_eq!(err.len(), 1, "{src}: {err:?}");
            assert!(err[0].message.contains(needle), "{src}: {err:?}");
        }
    }

    #[test]
    fn invalid_char_is_e001() {
        let err = lex("let x = 1 $ 2;").unwrap_err();
        assert_eq!(err[0].code, "E001");
    }

    #[test]
    fn octal_exponent_and_pipeline_literals() {
        let toks = lex("0o777 0o17 1e3 1.5e-2 2E+6 x |> f").unwrap();
        assert_eq!(toks[0].tok, Tok::Int(511));
        assert_eq!(toks[1].tok, Tok::Int(15));
        assert_eq!(toks[2].tok, Tok::Float(1000.0));
        assert_eq!(toks[3].tok, Tok::Float(0.015));
        assert_eq!(toks[4].tok, Tok::Float(2_000_000.0));
        assert!(toks.iter().any(|t| t.tok == Tok::PipeGt));
        // `1 else` must not swallow the keyword as an exponent
        let toks = lex("1 else").unwrap();
        assert_eq!(toks[0].tok, Tok::Int(1));
        assert_eq!(toks[1].tok, Tok::Else);
    }

    #[test]
    fn invalid_radix_digits_are_e001() {
        for src in ["0o8", "0b2", "0xG", "0o", "0b"] {
            let err = lex(src).unwrap_err();
            assert_eq!(err[0].code, "E001", "{src}");
        }
        assert!(lex("0o8").unwrap_err()[0]
            .message
            .contains("invalid digit `8` in octal"));
    }

    #[test]
    fn hex_and_underscore_literals() {
        let toks = lex("0xFF 1_000 0b1010").unwrap();
        assert_eq!(toks[0].tok, Tok::Int(255));
        assert_eq!(toks[1].tok, Tok::Int(1000));
        assert_eq!(toks[2].tok, Tok::Int(10));
    }

    #[test]
    fn suffixed_and_char_literals() {
        let toks = lex("40i32 255u8 0xFFu8 18446744073709551615u64 1.5f32 2f32 'a' b'A'").unwrap();
        assert_eq!(toks[0].tok, Tok::Num(NumValue::Int32(40)));
        assert_eq!(toks[1].tok, Tok::Num(NumValue::Byte(255)));
        assert_eq!(toks[2].tok, Tok::Num(NumValue::Byte(255)));
        assert_eq!(toks[3].tok, Tok::Num(NumValue::UInt64(u64::MAX)));
        assert_eq!(toks[4].tok, Tok::Num(NumValue::Float32(1.5)));
        assert_eq!(toks[5].tok, Tok::Num(NumValue::Float32(2.0)));
        assert_eq!(toks[6].tok, Tok::Num(NumValue::Char('a')));
        assert_eq!(toks[7].tok, Tok::Num(NumValue::Byte(65)));
        // Hex digits that look like a suffix stay hex.
        let toks = lex("0x1f32").unwrap();
        assert_eq!(toks[0].tok, Tok::Int(0x1f32));
        // The signed-minimum magnitude lexes as IntMag; the
        // parser accepts it only directly after unary minus.
        let toks = lex("128i8").unwrap();
        assert_eq!(toks[0].tok, Tok::IntMag(128, NumSuffix::I8));
        for src in ["256u8", "5i33", "1.5i32", "1e40f32", "''", "'ab'", "b'é'"] {
            let err = lex(src).unwrap_err();
            assert_eq!(err[0].code, "E001", "{src}");
            assert_eq!(err.len(), 1, "{src}: {err:?}");
        }
    }

    #[test]
    fn raw_strings() {
        // No escapes: quotes and backslashes are literal,
        // and the value may span lines (HTML/JSON bodies).
        let toks = lex("let h = r#\"<a href=\"x\">\\n</a>\"#;").unwrap();
        assert!(toks
            .iter()
            .any(|t| t.tok == Tok::Str("<a href=\"x\">\\n</a>".to_string())));
        let toks = lex("let s = r\"a\\b\";").unwrap();
        assert!(toks.iter().any(|t| t.tok == Tok::Str("a\\b".to_string())));
        let toks = lex("let s = r##\"line1\n\"q\"# still\"##;").unwrap();
        assert!(toks
            .iter()
            .any(|t| t.tok == Tok::Str("line1\n\"q\"# still".to_string())));
        // `r` stays an ordinary identifier otherwise.
        let toks = lex("let r = 1; r + 2").unwrap();
        assert!(toks.iter().any(|t| t.tok == Tok::Ident("r".into())));
        for src in ["let s = r#\"open;", "let s = r\"open;"] {
            let err = lex(src).unwrap_err();
            assert_eq!(err[0].code, "E001", "{src}");
            assert!(err[0].message.contains("unterminated raw string"));
        }
    }
}
