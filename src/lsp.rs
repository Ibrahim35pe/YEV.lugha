//! YEV Studio foundation (M9): Language Server Protocol over stdio.
//! Supports initialize, initialized, shutdown, exit,
//! textDocument/didOpen + didChange (full and incremental) +
//! didClose + didSave with publishDiagnostics from the real YEV
//! checker on the editor buffer, hover, definition and completion.
//! Positions are UTF-16 code units, per the LSP specification.
//! JSON handling is minimal and dependency-free.
use std::io::{BufRead, Read, Write};

// ---- minimal JSON value parser ----

#[derive(Clone, Debug, PartialEq)]
enum Json {
    Null,
    Bool(bool),
    /// Raw number text (preserved verbatim for request ids).
    Num(String),
    Str(String),
    Arr(Vec<Json>),
    Obj(Vec<(String, Json)>),
}

impl Json {
    fn get(&self, key: &str) -> Option<&Json> {
        match self {
            Json::Obj(fields) => fields.iter().find(|(k, _)| k == key).map(|(_, v)| v),
            _ => None,
        }
    }
    fn as_str(&self) -> Option<&str> {
        match self {
            Json::Str(s) => Some(s),
            _ => None,
        }
    }
    fn as_usize(&self) -> Option<usize> {
        match self {
            Json::Num(n) => n.parse::<f64>().ok().map(|v| v.max(0.0) as usize),
            _ => None,
        }
    }
    /// Serialize back (used to echo request ids of any JSON type).
    fn to_compact(&self) -> String {
        match self {
            Json::Null => "null".into(),
            Json::Bool(b) => b.to_string(),
            Json::Num(n) => n.clone(),
            Json::Str(s) => format!("\"{}\"", crate::tools::json_escape(s)),
            Json::Arr(items) => format!(
                "[{}]",
                items
                    .iter()
                    .map(|i| i.to_compact())
                    .collect::<Vec<_>>()
                    .join(",")
            ),
            Json::Obj(fields) => format!(
                "{{{}}}",
                fields
                    .iter()
                    .map(|(k, v)| format!(
                        "\"{}\":{}",
                        crate::tools::json_escape(k),
                        v.to_compact()
                    ))
                    .collect::<Vec<_>>()
                    .join(",")
            ),
        }
    }
}

struct JsonParser<'a> {
    chars: Vec<char>,
    pos: usize,
    _marker: std::marker::PhantomData<&'a ()>,
}

impl JsonParser<'_> {
    fn parse(text: &str) -> Option<Json> {
        let mut p = JsonParser {
            chars: text.chars().collect(),
            pos: 0,
            _marker: std::marker::PhantomData,
        };
        let value = p.value()?;
        p.ws();
        if p.pos == p.chars.len() {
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
    fn peek(&mut self) -> Option<char> {
        self.ws();
        self.chars.get(self.pos).copied()
    }
    fn expect(&mut self, c: char) -> Option<()> {
        if self.peek() == Some(c) {
            self.pos += 1;
            Some(())
        } else {
            None
        }
    }
    fn literal(&mut self, word: &str) -> Option<()> {
        self.ws();
        for c in word.chars() {
            if self.chars.get(self.pos) != Some(&c) {
                return None;
            }
            self.pos += 1;
        }
        Some(())
    }
    fn value(&mut self) -> Option<Json> {
        match self.peek()? {
            '{' => {
                self.pos += 1;
                let mut fields = Vec::new();
                if self.expect('}').is_some() {
                    return Some(Json::Obj(fields));
                }
                loop {
                    let key = match self.value()? {
                        Json::Str(s) => s,
                        _ => return None,
                    };
                    self.expect(':')?;
                    let value = self.value()?;
                    fields.push((key, value));
                    if self.expect(',').is_some() {
                        continue;
                    }
                    self.expect('}')?;
                    return Some(Json::Obj(fields));
                }
            }
            '[' => {
                self.pos += 1;
                let mut items = Vec::new();
                if self.expect(']').is_some() {
                    return Some(Json::Arr(items));
                }
                loop {
                    items.push(self.value()?);
                    if self.expect(',').is_some() {
                        continue;
                    }
                    self.expect(']')?;
                    return Some(Json::Arr(items));
                }
            }
            '"' => self.string().map(Json::Str),
            't' => self.literal("true").map(|_| Json::Bool(true)),
            'f' => self.literal("false").map(|_| Json::Bool(false)),
            'n' => self.literal("null").map(|_| Json::Null),
            c if c == '-' || c.is_ascii_digit() => {
                let start = self.pos;
                while self.pos < self.chars.len()
                    && matches!(
                        self.chars[self.pos],
                        '-' | '+' | '.' | 'e' | 'E' | '0'..='9'
                    )
                {
                    self.pos += 1;
                }
                Some(Json::Num(self.chars[start..self.pos].iter().collect()))
            }
            _ => None,
        }
    }
    fn hex4(&mut self) -> Option<u32> {
        let mut code = 0u32;
        for _ in 0..4 {
            let c = *self.chars.get(self.pos)?;
            self.pos += 1;
            code = code * 16 + c.to_digit(16)?;
        }
        Some(code)
    }
    fn string(&mut self) -> Option<String> {
        self.expect('"')?;
        let mut out = String::new();
        loop {
            let c = *self.chars.get(self.pos)?;
            self.pos += 1;
            match c {
                '"' => return Some(out),
                '\\' => {
                    let e = *self.chars.get(self.pos)?;
                    self.pos += 1;
                    match e {
                        '"' => out.push('"'),
                        '\\' => out.push('\\'),
                        '/' => out.push('/'),
                        'b' => out.push('\u{08}'),
                        'f' => out.push('\u{0c}'),
                        'n' => out.push('\n'),
                        'r' => out.push('\r'),
                        't' => out.push('\t'),
                        'u' => {
                            let code = self.hex4()?;
                            if (0xD800..0xDC00).contains(&code) {
                                // High surrogate: combine with a
                                // following \uXXXX low surrogate.
                                if self.chars.get(self.pos) == Some(&'\\')
                                    && self.chars.get(self.pos + 1) == Some(&'u')
                                {
                                    self.pos += 2;
                                    let low = self.hex4()?;
                                    let combined = 0x10000
                                        + ((code - 0xD800) << 10)
                                        + low.wrapping_sub(0xDC00);
                                    out.push(char::from_u32(combined).unwrap_or('\u{FFFD}'));
                                } else {
                                    out.push('\u{FFFD}');
                                }
                            } else {
                                out.push(char::from_u32(code).unwrap_or('\u{FFFD}'));
                            }
                        }
                        _ => return None,
                    }
                }
                c => out.push(c),
            }
        }
    }
}

fn json_escape(s: &str) -> String {
    crate::tools::json_escape(s)
}

fn send(out: &mut impl Write, body: &str) {
    let _ = write!(out, "Content-Length: {}\r\n\r\n{}", body.len(), body);
    let _ = out.flush();
}

fn send_error(out: &mut impl Write, id: &Json, code: i64, message: &str) {
    send(
        out,
        &format!(
            "{{\"jsonrpc\":\"2.0\",\"id\":{},\"error\":{{\"code\":{code},\"message\":\"{}\"}}}}",
            id.to_compact(),
            json_escape(message)
        ),
    );
}

/// Percent-decode a file:// URI into a filesystem path.
fn uri_to_path(uri: &str) -> String {
    let raw = uri.strip_prefix("file://").unwrap_or(uri);
    let bytes = raw.as_bytes();
    let mut out = Vec::new();
    let mut i = 0;
    while i < bytes.len() {
        if bytes[i] == b'%'
            && i + 2 < bytes.len()
            && (bytes[i + 1] as char).is_ascii_hexdigit()
            && (bytes[i + 2] as char).is_ascii_hexdigit()
        {
            let hex = std::str::from_utf8(&bytes[i + 1..i + 3]).unwrap_or("00");
            out.push(u8::from_str_radix(hex, 16).unwrap_or(b'%'));
            i += 3;
        } else {
            out.push(bytes[i]);
            i += 1;
        }
    }
    String::from_utf8_lossy(&out).to_string()
}

/// UTF-16 code-unit column for a 1-based char column on `line_text`.
fn utf16_col(line_text: &str, char_col_1based: usize) -> usize {
    line_text
        .chars()
        .take(char_col_1based.saturating_sub(1))
        .map(|c| c.len_utf16())
        .sum()
}

/// Char index for a UTF-16 code-unit offset within `line_text`.
fn char_index_at_utf16(line_text: &str, utf16_offset: usize) -> usize {
    let mut units = 0usize;
    for (idx, c) in line_text.chars().enumerate() {
        if units >= utf16_offset {
            return idx;
        }
        units += c.len_utf16();
    }
    line_text.chars().count()
}

fn publish_diagnostics(out: &mut impl Write, uri: &str, source: &str) -> Vec<String> {
    let path = uri_to_path(uri);
    // Diagnostics come from the editor buffer, never the disk copy.
    let errors = crate::check_source_files(&path, source);
    // Group by file: errors in imported files are published to
    // those files' URIs; the root keeps the client's URI.
    let mut groups: Vec<(String, String, Vec<String>)> = Vec::new();
    let ensure_group = |groups: &mut Vec<(String, String, Vec<String>)>, file: &str| -> usize {
        if let Some(i) = groups.iter().position(|(f, _, _)| f == file) {
            i
        } else {
            let group_uri = if file == path {
                uri.to_string()
            } else if file.starts_with('/') {
                format!("file://{file}")
            } else {
                file.to_string()
            };
            groups.push((file.to_string(), group_uri, Vec::new()));
            groups.len() - 1
        }
    };
    ensure_group(&mut groups, &path);
    for fd in &errors {
        let d = &fd.diag;
        let line = d.span.line.saturating_sub(1);
        let file_source;
        let text: &str = if fd.file == path {
            source
        } else {
            file_source = std::fs::read_to_string(&fd.file).unwrap_or_default();
            // Leak is avoided by computing the column inline below;
            // keep the string alive via a shadow binding.
            let line_text = file_source.lines().nth(line).unwrap_or("");
            let col = utf16_col(line_text, d.span.col);
            let idx = ensure_group(&mut groups, &fd.file);
            groups[idx].2.push(format!(
                "{{\"range\":{{\"start\":{{\"line\":{line},\"character\":{col}}},\"end\":{{\"line\":{line},\"character\":{}}}}},\"severity\":1,\"code\":\"{}\",\"source\":\"yevc\",\"message\":\"{}\"}}",
                col + 1,
                d.code,
                json_escape(&d.message)
            ));
            continue;
        };
        let line_text = text.lines().nth(line).unwrap_or("");
        let col = utf16_col(line_text, d.span.col);
        let idx = ensure_group(&mut groups, &fd.file);
        groups[idx].2.push(format!(
            "{{\"range\":{{\"start\":{{\"line\":{line},\"character\":{col}}},\"end\":{{\"line\":{line},\"character\":{}}}}},\"severity\":1,\"code\":\"{}\",\"source\":\"yevc\",\"message\":\"{}\"}}",
            col + 1,
            d.code,
            json_escape(&d.message)
        ));
    }
    let mut published = Vec::new();
    for (_, group_uri, diags) in groups {
        published.push(group_uri.clone());
        send(
            out,
            &format!(
                "{{\"jsonrpc\":\"2.0\",\"method\":\"textDocument/publishDiagnostics\",\"params\":{{\"uri\":\"{}\",\"diagnostics\":[{}]}}}}",
                json_escape(&group_uri),
                diags.join(",")
            ),
        );
    }
    published
}

/// Publish diagnostics for `uri`, clearing diagnostics previously
/// published for imported files that no longer have errors.
fn publish_and_clear_stale(
    out: &mut impl Write,
    published: &mut std::collections::HashMap<String, Vec<String>>,
    uri: &str,
    source: &str,
) {
    let now = publish_diagnostics(out, uri, source);
    if let Some(before) = published.get(uri) {
        for old in before {
            if !now.contains(old) {
                publish_empty(out, old);
            }
        }
    }
    published.insert(uri.to_string(), now);
}

fn publish_empty(out: &mut impl Write, uri: &str) {
    send(
        out,
        &format!(
            "{{\"jsonrpc\":\"2.0\",\"method\":\"textDocument/publishDiagnostics\",\"params\":{{\"uri\":\"{}\",\"diagnostics\":[]}}}}",
            json_escape(uri)
        ),
    );
}

/// Word at an LSP position (line, UTF-16 character).
fn word_at(source: &str, line: usize, character_utf16: usize) -> String {
    let Some(text) = source.lines().nth(line) else {
        return String::new();
    };
    let chars: Vec<char> = text.chars().collect();
    if chars.is_empty() {
        return String::new();
    }
    let mut idx = char_index_at_utf16(text, character_utf16).min(chars.len() - 1);
    if !(chars[idx].is_alphanumeric() || chars[idx] == '_') {
        if idx > 0 && (chars[idx - 1].is_alphanumeric() || chars[idx - 1] == '_') {
            idx -= 1;
        } else {
            return String::new();
        }
    }
    let mut start = idx;
    while start > 0 && (chars[start - 1].is_alphanumeric() || chars[start - 1] == '_') {
        start -= 1;
    }
    let mut end = idx;
    while end + 1 < chars.len() && (chars[end + 1].is_alphanumeric() || chars[end + 1] == '_') {
        end += 1;
    }
    chars[start..=end].iter().collect()
}

/// Find a declaration for `name`: (line, UTF-16 col, signature text).
fn find_decl(source: &str, name: &str) -> Option<(usize, usize, String)> {
    for (i, line) in source.lines().enumerate() {
        let trimmed = line.trim_start();
        for kw in ["fn ", "struct ", "enum ", "trait ", "const ", "type "] {
            if let Some(rest) = trimmed.strip_prefix(kw) {
                let decl_name: String = rest
                    .chars()
                    .take_while(|c| c.is_alphanumeric() || *c == '_')
                    .collect();
                if decl_name == name {
                    let byte_col = line.find(name).unwrap_or(0);
                    let char_col = line[..byte_col].chars().count() + 1;
                    let sig = trimmed.trim_end_matches('{').trim().to_string();
                    return Some((i, utf16_col(line, char_col), sig));
                }
            }
        }
    }
    None
}

/// Byte offset of an LSP position in `source`.
fn offset_at(source: &str, line: usize, character_utf16: usize) -> usize {
    let mut offset = 0usize;
    for (i, text) in source.split_inclusive('\n').enumerate() {
        if i == line {
            let line_text = text.trim_end_matches(['\n', '\r']);
            let char_idx = char_index_at_utf16(line_text, character_utf16);
            return offset
                + line_text
                    .char_indices()
                    .nth(char_idx)
                    .map(|(b, _)| b)
                    .unwrap_or(line_text.len());
        }
        offset += text.len();
    }
    source.len()
}

/// Apply one didChange content change (full text or ranged edit).
fn apply_change(source: &str, change: &Json) -> Option<String> {
    let text = change.get("text")?.as_str()?;
    match change.get("range") {
        None => Some(text.to_string()),
        Some(range) => {
            let start = range.get("start")?;
            let end = range.get("end")?;
            let start_off = offset_at(
                source,
                start.get("line")?.as_usize()?,
                start.get("character")?.as_usize()?,
            );
            let end_off = offset_at(
                source,
                end.get("line")?.as_usize()?,
                end.get("character")?.as_usize()?,
            );
            if start_off > end_off || end_off > source.len() {
                return None;
            }
            let mut out = String::with_capacity(source.len() + text.len());
            out.push_str(&source[..start_off]);
            out.push_str(text);
            out.push_str(&source[end_off..]);
            Some(out)
        }
    }
}

const KEYWORDS: &[&str] = &[
    "fn",
    "let",
    "var",
    "const",
    "struct",
    "enum",
    "impl",
    "trait",
    "type",
    "if",
    "else",
    "while",
    "for",
    "in",
    "loop",
    "match",
    "return",
    "break",
    "continue",
    "import",
    "true",
    "false",
    "mut",
    "async",
    "await",
    "defer",
    "select",
    "guard",
    "generator",
    "yield",
    "requires",
    "ensures",
    "get",
    "set",
];
const BUILTINS: &[&str] = &[
    "print",
    "println",
    "eprint",
    "eprintln",
    "panic",
    "read_file",
    "write_file",
    "append_file",
    "file_exists",
    "remove_file",
    "input",
    "env",
    "time_ms",
    "sleep_ms",
    "arg",
    "arg_count",
    "exit",
    "toFloat",
    "toInt",
    "to_string",
    "char_string",
    "tcp_connect",
    "tcp_listen",
    "tcp_accept",
    "tcp_send",
    "tcp_recv",
    "tcp_close",
    "spawn",
    "channel",
    "byte_string",
];

pub fn run() -> std::process::ExitCode {
    let stdin = std::io::stdin();
    let mut reader = stdin.lock();
    let mut out = std::io::stdout().lock();
    let mut docs: std::collections::HashMap<String, String> = std::collections::HashMap::new();
    let mut shutdown = false;
    let mut published: std::collections::HashMap<String, Vec<String>> =
        std::collections::HashMap::new();
    loop {
        // headers (names are case-insensitive)
        let mut content_length: Option<usize> = None;
        loop {
            let mut line = String::new();
            match reader.read_line(&mut line) {
                // EOF: success only after a proper shutdown.
                Ok(0) => {
                    return if shutdown {
                        std::process::ExitCode::SUCCESS
                    } else {
                        std::process::ExitCode::from(1)
                    }
                }
                Ok(_) => {}
                Err(_) => return std::process::ExitCode::from(1),
            }
            let line = line.trim();
            if line.is_empty() {
                break;
            }
            if let Some((name, value)) = line.split_once(':') {
                if name.trim().eq_ignore_ascii_case("content-length") {
                    content_length = value.trim().parse().ok();
                }
            }
        }
        let Some(len) = content_length else {
            return std::process::ExitCode::from(1);
        };
        let mut buf = vec![0u8; len];
        if reader.read_exact(&mut buf).is_err() {
            return std::process::ExitCode::from(1);
        }
        let text = String::from_utf8_lossy(&buf).to_string();
        let Some(msg) = JsonParser::parse(&text) else {
            send_error(&mut out, &Json::Null, -32700, "parse error");
            continue;
        };
        let id = msg.get("id").cloned();
        let Some(method) = msg
            .get("method")
            .and_then(|m| m.as_str())
            .map(|s| s.to_string())
        else {
            // A response from the client, or a malformed request.
            if let Some(idv) = &id {
                if msg.get("result").is_none() && msg.get("error").is_none() {
                    send_error(&mut out, idv, -32600, "invalid request: missing method");
                }
            }
            continue;
        };
        if shutdown && method != "exit" {
            if let Some(id) = &id {
                send_error(&mut out, id, -32600, "invalid request: server is shut down");
            }
            continue;
        }
        let params = msg.get("params").cloned().unwrap_or(Json::Null);
        match method.as_str() {
            "initialize" => {
                let id = id.unwrap_or(Json::Num("1".into()));
                send(
                    &mut out,
                    &format!(
                        "{{\"jsonrpc\":\"2.0\",\"id\":{},\"result\":{{\"capabilities\":{{\"textDocumentSync\":{{\"openClose\":true,\"change\":1,\"save\":true}},\"hoverProvider\":true,\"definitionProvider\":true,\"completionProvider\":{{\"triggerCharacters\":[\".\"]}}}},\"serverInfo\":{{\"name\":\"yev-lsp\",\"version\":\"{}\"}}}}}}",
                        id.to_compact(),
                        crate::VERSION
                    ),
                );
            }
            "initialized" | "$/cancelRequest" | "$/setTrace" => {}
            "shutdown" => {
                shutdown = true;
                if let Some(id) = &id {
                    send(
                        &mut out,
                        &format!(
                            "{{\"jsonrpc\":\"2.0\",\"id\":{},\"result\":null}}",
                            id.to_compact()
                        ),
                    );
                }
            }
            "exit" => {
                return if shutdown {
                    std::process::ExitCode::SUCCESS
                } else {
                    std::process::ExitCode::from(1)
                };
            }
            "textDocument/didOpen" => {
                let doc = params.get("textDocument");
                let uri = doc
                    .and_then(|d| d.get("uri"))
                    .and_then(|u| u.as_str())
                    .unwrap_or_default()
                    .to_string();
                let source = doc
                    .and_then(|d| d.get("text"))
                    .and_then(|t| t.as_str())
                    .unwrap_or_default()
                    .to_string();
                docs.insert(uri.clone(), source.clone());
                publish_and_clear_stale(&mut out, &mut published, &uri, &source);
            }
            "textDocument/didChange" => {
                let uri = params
                    .get("textDocument")
                    .and_then(|d| d.get("uri"))
                    .and_then(|u| u.as_str())
                    .unwrap_or_default()
                    .to_string();
                let mut source = docs.get(&uri).cloned().unwrap_or_default();
                if let Some(Json::Arr(changes)) = params.get("contentChanges") {
                    for change in changes {
                        if let Some(next) = apply_change(&source, change) {
                            source = next;
                        }
                    }
                }
                docs.insert(uri.clone(), source.clone());
                publish_and_clear_stale(&mut out, &mut published, &uri, &source);
            }
            "textDocument/didSave" => {
                let uri = params
                    .get("textDocument")
                    .and_then(|d| d.get("uri"))
                    .and_then(|u| u.as_str())
                    .unwrap_or_default()
                    .to_string();
                let source = params
                    .get("text")
                    .and_then(|t| t.as_str())
                    .map(|s| s.to_string())
                    .or_else(|| docs.get(&uri).cloned())
                    .unwrap_or_default();
                docs.insert(uri.clone(), source.clone());
                publish_and_clear_stale(&mut out, &mut published, &uri, &source);
            }
            "textDocument/didClose" => {
                let uri = params
                    .get("textDocument")
                    .and_then(|d| d.get("uri"))
                    .and_then(|u| u.as_str())
                    .unwrap_or_default()
                    .to_string();
                docs.remove(&uri);
                if let Some(uris) = published.remove(&uri) {
                    for old in &uris {
                        if old != &uri {
                            publish_empty(&mut out, old);
                        }
                    }
                }
                publish_empty(&mut out, &uri);
            }
            "textDocument/hover" | "textDocument/definition" => {
                let id = id.unwrap_or(Json::Num("1".into()));
                let uri = params
                    .get("textDocument")
                    .and_then(|d| d.get("uri"))
                    .and_then(|u| u.as_str())
                    .unwrap_or_default()
                    .to_string();
                let position = params.get("position");
                let line = position
                    .and_then(|p| p.get("line"))
                    .and_then(|v| v.as_usize())
                    .unwrap_or(0);
                let character = position
                    .and_then(|p| p.get("character"))
                    .and_then(|v| v.as_usize())
                    .unwrap_or(0);
                let source = docs.get(&uri).cloned().unwrap_or_default();
                let word = word_at(&source, line, character);
                let decl = find_decl(&source, &word);
                if method == "textDocument/hover" {
                    let result = match &decl {
                        Some((_, _, sig)) => format!(
                            "{{\"contents\":{{\"kind\":\"markdown\",\"value\":\"```yev\\n{}\\n```\"}}}}",
                            json_escape(sig)
                        ),
                        None if BUILTINS.contains(&word.as_str()) => format!(
                            "{{\"contents\":{{\"kind\":\"markdown\",\"value\":\"YEV builtin `{}`\"}}}}",
                            json_escape(&word)
                        ),
                        None => "null".to_string(),
                    };
                    send(
                        &mut out,
                        &format!(
                            "{{\"jsonrpc\":\"2.0\",\"id\":{},\"result\":{result}}}",
                            id.to_compact()
                        ),
                    );
                } else {
                    let result = match &decl {
                        Some((dline, dcol, _)) => format!(
                            "{{\"uri\":\"{}\",\"range\":{{\"start\":{{\"line\":{dline},\"character\":{dcol}}},\"end\":{{\"line\":{dline},\"character\":{}}}}}}}",
                            json_escape(&uri),
                            dcol + word.chars().map(|c| c.len_utf16()).sum::<usize>()
                        ),
                        None => "null".to_string(),
                    };
                    send(
                        &mut out,
                        &format!(
                            "{{\"jsonrpc\":\"2.0\",\"id\":{},\"result\":{result}}}",
                            id.to_compact()
                        ),
                    );
                }
            }
            "textDocument/completion" => {
                let id = id.unwrap_or(Json::Num("1".into()));
                let uri = params
                    .get("textDocument")
                    .and_then(|d| d.get("uri"))
                    .and_then(|u| u.as_str())
                    .unwrap_or_default()
                    .to_string();
                let source = docs.get(&uri).cloned().unwrap_or_default();
                let mut items: Vec<String> = Vec::new();
                for kw in KEYWORDS {
                    items.push(format!("{{\"label\":\"{kw}\",\"kind\":14}}"));
                }
                for b in BUILTINS {
                    items.push(format!(
                        "{{\"label\":\"{b}\",\"kind\":3,\"detail\":\"YEV builtin\"}}"
                    ));
                }
                for line in source.lines() {
                    let trimmed = line.trim_start();
                    for kw in ["fn ", "struct ", "enum ", "trait ", "const "] {
                        if let Some(rest) = trimmed.strip_prefix(kw) {
                            let name: String = rest
                                .chars()
                                .take_while(|c| c.is_alphanumeric() || *c == '_')
                                .collect();
                            if !name.is_empty() {
                                items.push(format!(
                                    "{{\"label\":\"{}\",\"kind\":3,\"detail\":\"{}\"}}",
                                    json_escape(&name),
                                    json_escape(trimmed.trim_end_matches('{').trim())
                                ));
                            }
                        }
                    }
                }
                send(
                    &mut out,
                    &format!(
                        "{{\"jsonrpc\":\"2.0\",\"id\":{},\"result\":[{}]}}",
                        id.to_compact(),
                        items.join(",")
                    ),
                );
            }
            _ => {
                // Unknown request: JSON-RPC method-not-found error.
                // Unknown notifications are ignored.
                if let Some(id) = &id {
                    send_error(&mut out, id, -32601, &format!("method not found: {method}"));
                }
            }
        }
    }
}
