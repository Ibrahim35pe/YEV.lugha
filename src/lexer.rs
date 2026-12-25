use crate::diag::{Diagnostic, Span};

#[derive(Clone, Debug, PartialEq)]
pub enum Tok {
    Ident(String),
    Int(i64),
    Float(f64),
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
    Question,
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
            Tok::Question => "?",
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

const RESERVED_LATER: &[&str] = &["actor", "module", "pub", "unsafe", "throws", "try"];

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
            adv!();
            adv!();
            let mut closed = false;
            while i < chars.len() {
                if chars[i] == '*' && i + 1 < chars.len() && chars[i + 1] == '/' {
                    adv!();
                    adv!();
                    closed = true;
                    break;
                }
                adv!();
            }
            if !closed {
                errors.push(Diagnostic::new(span, "E001", "unterminated block comment"));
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
                    let mut in_str = false;
                    while i < chars.len() && depth > 0 {
                        let e = chars[i];
                        if in_str {
                            expr_src.push(adv!());
                            if e == '\\' && i < chars.len() {
                                expr_src.push(adv!());
                            } else if e == '"' {
                                in_str = false;
                            }
                            continue;
                        }
                        if e == '"' {
                            in_str = true;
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
                let cleaned: String = s.chars().filter(|&ch| ch != '_').collect();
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
                    match i64::from_str_radix(&cleaned, radix) {
                        Ok(n) => out.push(Token {
                            tok: Tok::Int(n),
                            span,
                        }),
                        Err(_) => errors.push(Diagnostic::new(
                            span,
                            "E001",
                            format!("{kind} literal `{prefix}{s}` is out of range for Int"),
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
            let cleaned: String = s.chars().filter(|&ch| ch != '_').collect();
            if is_float {
                match cleaned.parse::<f64>() {
                    Ok(n) => out.push(Token {
                        tok: Tok::Float(n),
                        span,
                    }),
                    Err(_) => errors.push(Diagnostic::new(
                        span,
                        "E001",
                        format!("invalid float literal `{s}`"),
                    )),
                }
            } else {
                match cleaned.parse::<i64>() {
                    Ok(n) => out.push(Token {
                        tok: Tok::Int(n),
                        span,
                    }),
                    Err(_) => errors.push(Diagnostic::new(
                        span,
                        "E001",
                        format!("integer literal `{s}` is out of range for Int"),
                    )),
                }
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
                    format!("invalid character `{c}`"),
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
}
