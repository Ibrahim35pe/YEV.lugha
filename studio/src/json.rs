//! Minimal JSON parse/escape, std-only. Enough for the registry and
//! Studio APIs; not a general-purpose JSON library.

#[derive(Debug, Clone, PartialEq)]
pub enum Json {
    Null,
    Bool(bool),
    Num(f64),
    Str(String),
    Arr(Vec<Json>),
    Obj(Vec<(String, Json)>),
}

impl Json {
    pub fn get(&self, key: &str) -> Option<&Json> {
        match self {
            Json::Obj(pairs) => pairs.iter().find(|(k, _)| k == key).map(|(_, v)| v),
            _ => None,
        }
    }
    pub fn as_str(&self) -> Option<&str> {
        match self {
            Json::Str(s) => Some(s),
            _ => None,
        }
    }
    pub fn as_arr(&self) -> Option<&[Json]> {
        match self {
            Json::Arr(a) => Some(a),
            _ => None,
        }
    }
    pub fn as_f64(&self) -> Option<f64> {
        match self {
            Json::Num(n) => Some(*n),
            _ => None,
        }
    }
    pub fn as_i64(&self) -> Option<i64> {
        self.as_f64().map(|n| n as i64)
    }
    pub fn as_bool(&self) -> Option<bool> {
        match self {
            Json::Bool(b) => Some(*b),
            _ => None,
        }
    }
    /// Convenience constructors for building protocol messages.
    pub fn obj(pairs: Vec<(&str, Json)>) -> Json {
        Json::Obj(pairs.into_iter().map(|(k, v)| (k.to_string(), v)).collect())
    }
    pub fn str(s: impl Into<String>) -> Json {
        Json::Str(s.into())
    }
    pub fn num(n: i64) -> Json {
        Json::Num(n as f64)
    }
}

/// Serialize a parsed/built value back to JSON text. Integral
/// numbers print without a fraction so LSP/DAP ids, lines and
/// columns stay exact integers on the wire.
pub fn stringify(value: &Json) -> String {
    let mut out = String::new();
    write_json(value, &mut out);
    out
}

fn write_json(value: &Json, out: &mut String) {
    match value {
        Json::Null => out.push_str("null"),
        Json::Bool(b) => out.push_str(if *b { "true" } else { "false" }),
        Json::Num(n) => {
            if n.is_finite() && n.fract() == 0.0 && n.abs() < 9_007_199_254_740_992.0 {
                out.push_str(&format!("{}", *n as i64));
            } else {
                out.push_str(&format!("{n}"));
            }
        }
        Json::Str(s) => out.push_str(&quoted(s)),
        Json::Arr(items) => {
            out.push('[');
            for (i, item) in items.iter().enumerate() {
                if i > 0 {
                    out.push(',');
                }
                write_json(item, out);
            }
            out.push(']');
        }
        Json::Obj(pairs) => {
            out.push('{');
            for (i, (key, val)) in pairs.iter().enumerate() {
                if i > 0 {
                    out.push(',');
                }
                out.push_str(&quoted(key));
                out.push(':');
                write_json(val, out);
            }
            out.push('}');
        }
    }
}

pub fn escape(s: &str) -> String {
    let mut out = String::new();
    for c in s.chars() {
        match c {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            '\u{08}' => out.push_str("\\b"),
            '\u{0c}' => out.push_str("\\f"),
            c if (c as u32) < 0x20 => out.push_str(&format!("\\u{:04x}", c as u32)),
            c => out.push(c),
        }
    }
    out
}

/// A JSON string literal, quotes included.
pub fn quoted(s: &str) -> String {
    format!("\"{}\"", escape(s))
}

pub fn parse(text: &str) -> Result<Json, String> {
    struct P<'a> {
        chars: std::iter::Peekable<std::str::Chars<'a>>,
    }
    impl P<'_> {
        fn ws(&mut self) {
            while matches!(self.chars.peek(), Some(c) if c.is_whitespace()) {
                self.chars.next();
            }
        }
        fn expect(&mut self, want: char) -> Result<(), String> {
            self.ws();
            match self.chars.next() {
                Some(c) if c == want => Ok(()),
                other => Err(format!("expected `{want}`, found {other:?}")),
            }
        }
        fn value(&mut self, depth: usize) -> Result<Json, String> {
            if depth > 64 {
                return Err("JSON nesting too deep".into());
            }
            self.ws();
            match self.chars.peek() {
                Some('{') => {
                    self.chars.next();
                    let mut pairs = Vec::new();
                    self.ws();
                    if self.chars.peek() == Some(&'}') {
                        self.chars.next();
                        return Ok(Json::Obj(pairs));
                    }
                    loop {
                        let key = match self.value(depth + 1)? {
                            Json::Str(s) => s,
                            _ => return Err("object key is not a string".into()),
                        };
                        self.expect(':')?;
                        let val = self.value(depth + 1)?;
                        pairs.push((key, val));
                        self.ws();
                        match self.chars.next() {
                            Some(',') => continue,
                            Some('}') => break,
                            other => return Err(format!("expected `,` or `}}`, found {other:?}")),
                        }
                    }
                    Ok(Json::Obj(pairs))
                }
                Some('[') => {
                    self.chars.next();
                    let mut items = Vec::new();
                    self.ws();
                    if self.chars.peek() == Some(&']') {
                        self.chars.next();
                        return Ok(Json::Arr(items));
                    }
                    loop {
                        items.push(self.value(depth + 1)?);
                        self.ws();
                        match self.chars.next() {
                            Some(',') => continue,
                            Some(']') => break,
                            other => return Err(format!("expected `,` or `]`, found {other:?}")),
                        }
                    }
                    Ok(Json::Arr(items))
                }
                Some('"') => Ok(Json::Str(self.string()?)),
                Some('t') => self.literal("true", Json::Bool(true)),
                Some('f') => self.literal("false", Json::Bool(false)),
                Some('n') => self.literal("null", Json::Null),
                Some(_) => self.number(),
                None => Err("unexpected end of JSON".into()),
            }
        }
        fn literal(&mut self, word: &str, val: Json) -> Result<Json, String> {
            for want in word.chars() {
                if self.chars.next() != Some(want) {
                    return Err(format!("invalid JSON literal, expected `{word}`"));
                }
            }
            Ok(val)
        }
        fn number(&mut self) -> Result<Json, String> {
            let mut text = String::new();
            while matches!(self.chars.peek(), Some(c) if c.is_ascii_digit() || matches!(c, '-' | '+' | '.' | 'e' | 'E'))
            {
                text.push(self.chars.next().unwrap());
            }
            text.parse::<f64>()
                .map(Json::Num)
                .map_err(|_| format!("invalid JSON number `{text}`"))
        }
        fn hex4(&mut self) -> Result<u32, String> {
            let mut code = 0u32;
            for _ in 0..4 {
                let c = self.chars.next().ok_or("truncated \\u escape")?;
                code = code * 16 + c.to_digit(16).ok_or("invalid \\u escape")?;
            }
            Ok(code)
        }
        fn string(&mut self) -> Result<String, String> {
            self.expect('"')?;
            let mut out = String::new();
            loop {
                match self.chars.next() {
                    None => return Err("unterminated JSON string".into()),
                    Some('"') => return Ok(out),
                    Some('\\') => match self.chars.next() {
                        Some('"') => out.push('"'),
                        Some('\\') => out.push('\\'),
                        Some('/') => out.push('/'),
                        Some('n') => out.push('\n'),
                        Some('t') => out.push('\t'),
                        Some('r') => out.push('\r'),
                        Some('b') => out.push('\u{08}'),
                        Some('f') => out.push('\u{0c}'),
                        Some('u') => {
                            let code = self.hex4()?;
                            if (0xD800..0xDC00).contains(&code) {
                                if self.chars.next() == Some('\\') && self.chars.next() == Some('u')
                                {
                                    let low = self.hex4()?;
                                    let combined = 0x10000
                                        + ((code - 0xD800) << 10)
                                        + low.wrapping_sub(0xDC00);
                                    out.push(char::from_u32(combined).unwrap_or('\u{FFFD}'));
                                } else {
                                    return Err("unpaired surrogate in JSON string".into());
                                }
                            } else {
                                out.push(char::from_u32(code).unwrap_or('\u{FFFD}'));
                            }
                        }
                        other => return Err(format!("invalid JSON escape {other:?}")),
                    },
                    Some(c) => out.push(c),
                }
            }
        }
    }
    let mut p = P {
        chars: text.chars().peekable(),
    };
    let value = p.value(0)?;
    p.ws();
    if p.chars.next().is_some() {
        return Err("trailing characters after JSON value".into());
    }
    Ok(value)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parse_and_escape() {
        let v = parse(r#"{"s":"a\"b\\c\nd","n":-1.5e2,"a":[true,false,null]}"#).unwrap();
        assert_eq!(v.get("s").unwrap().as_str(), Some("a\"b\\c\nd"));
        assert_eq!(quoted("a\"b\n"), "\"a\\\"b\\n\"");
        assert!(parse("").is_err());
        assert!(parse("[1 2]").is_err());
    }
}
