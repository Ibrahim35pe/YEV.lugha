//! YEV Studio foundation (M9): Language Server Protocol over stdio.
//! Supports initialize, initialized, shutdown, exit,
//! textDocument/didOpen + didChange (full and incremental) +
//! didClose + didSave with publishDiagnostics from the real YEV
//! checker on the editor buffer, hover, definition, completion,
//! document symbols, references, rename (with prepareRename),
//! document formatting, semantic tokens (full and range) and
//! workspace symbols over open documents.
//! Positions are UTF-16 code units, per the LSP specification.
//!
//! Honest scope: references/rename cover top-level declarations
//! (fn/struct/enum/trait/const/type) within the one open file,
//! token-based so strings and comments never match and member
//! accesses (`x.name`, `Type::name`, `name:` fields) are excluded;
//! locals, fields, methods and other files are not renamed, and
//! a local binding that shadows a top-level name is not tracked.
//! Symbols come from the expanded AST, so a `class` appears as
//! its struct with methods merged in, and `@derive` methods may
//! appear under their impl. Formatting refuses metaprogramming
//! files (see `crate::fmt::META_REFUSAL`) instead of printing
//! the expansion.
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
    "lazy",
    "actor",
    "yield",
    "requires",
    "invariant",
    "variant",
    "ensures",
    "get",
    "set",
    "class",
    "interface",
    "extends",
    "implements",
    "abstract",
    "final",
    "sealed",
    "override",
    "protected",
    "private",
    "pub",
    "super",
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
    "toInt8",
    "toInt16",
    "toInt32",
    "toByte",
    "toUInt16",
    "toUInt32",
    "toUInt64",
    "toFloat32",
    "toChar",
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
    "cancel_token",
    "sleep_cancellable",
    "spawn_cancellable",
    "byte_string",
    "os_random",
    "downcast",
    "is_a",
    "class_name",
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
                        "{{\"jsonrpc\":\"2.0\",\"id\":{},\"result\":{{\"capabilities\":{{\"textDocumentSync\":{{\"openClose\":true,\"change\":1,\"save\":true}},\"hoverProvider\":true,\"definitionProvider\":true,\"completionProvider\":{{\"triggerCharacters\":[\".\"]}},\"documentSymbolProvider\":true,\"referencesProvider\":true,\"renameProvider\":{{\"prepareProvider\":true}},\"documentFormattingProvider\":true,\"workspaceSymbolProvider\":true,\"semanticTokensProvider\":{{\"legend\":{{\"tokenTypes\":[\"keyword\",\"function\",\"type\",\"variable\",\"property\",\"enumMember\",\"string\",\"number\"],\"tokenModifiers\":[\"declaration\",\"readonly\"]}},\"full\":true,\"range\":true}}}},\"serverInfo\":{{\"name\":\"yev-lsp\",\"version\":\"{}\"}}}}}}",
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
            "textDocument/documentSymbol" => {
                let id = id.unwrap_or(Json::Num("1".into()));
                let uri = params
                    .get("textDocument")
                    .and_then(|d| d.get("uri"))
                    .and_then(|u| u.as_str())
                    .unwrap_or_default()
                    .to_string();
                let source = docs.get(&uri).cloned().unwrap_or_default();
                let symbols = document_symbols(&source)
                    .iter()
                    .map(|s| s.to_json())
                    .collect::<Vec<_>>()
                    .join(",");
                send(
                    &mut out,
                    &format!(
                        "{{\"jsonrpc\":\"2.0\",\"id\":{},\"result\":[{symbols}]}}",
                        id.to_compact()
                    ),
                );
            }
            "textDocument/references" | "textDocument/prepareRename" | "textDocument/rename" => {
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
                let word = word_range_at(&source, line, character);
                let decl = word.as_ref().and_then(|(w, _, _)| {
                    top_level_decls(&source)
                        .into_iter()
                        .find(|(n, _, _, _)| n == w)
                });
                match method.as_str() {
                    "textDocument/references" => {
                        let include_declaration = params
                            .get("context")
                            .and_then(|c| c.get("includeDeclaration"))
                            != Some(&Json::Bool(false));
                        let locations = match (&word, &decl) {
                            (Some((w, _, _)), Some((_, _, decl_span, _))) => {
                                occurrences(&source, w, *decl_span, include_declaration)
                                    .iter()
                                    .map(|(s, e)| {
                                        format!(
                                            "{{\"uri\":\"{}\",\"range\":{}}}",
                                            json_escape(&uri),
                                            range_json(*s, *e)
                                        )
                                    })
                                    .collect::<Vec<_>>()
                                    .join(",")
                            }
                            _ => String::new(),
                        };
                        send(
                            &mut out,
                            &format!(
                                "{{\"jsonrpc\":\"2.0\",\"id\":{},\"result\":[{locations}]}}",
                                id.to_compact()
                            ),
                        );
                    }
                    "textDocument/prepareRename" => {
                        let result = match (&word, &decl) {
                            (Some((w, s, e)), Some(_)) => format!(
                                "{{\"range\":{},\"placeholder\":\"{}\"}}",
                                range_json(*s, *e),
                                json_escape(w)
                            ),
                            _ => "null".to_string(),
                        };
                        send(
                            &mut out,
                            &format!(
                                "{{\"jsonrpc\":\"2.0\",\"id\":{},\"result\":{result}}}",
                                id.to_compact()
                            ),
                        );
                    }
                    _ => {
                        // textDocument/rename
                        let new_name = params
                            .get("newName")
                            .and_then(|n| n.as_str())
                            .unwrap_or_default()
                            .to_string();
                        match (&word, &decl) {
                            (Some((w, _, _)), Some((_, _, decl_span, _))) => {
                                match valid_new_name(&new_name, &source, w) {
                                    Ok(()) => {
                                        let edits = occurrences(
                                            &source,
                                            w,
                                            *decl_span,
                                            true,
                                        )
                                        .iter()
                                        .map(|(s, e)| {
                                            format!(
                                                "{{\"range\":{},\"newText\":\"{}\"}}",
                                                range_json(*s, *e),
                                                json_escape(&new_name)
                                            )
                                        })
                                        .collect::<Vec<_>>()
                                        .join(",");
                                        send(
                                            &mut out,
                                            &format!(
                                                "{{\"jsonrpc\":\"2.0\",\"id\":{},\"result\":{{\"changes\":{{\"{}\":[{edits}]}}}}}}",
                                                id.to_compact(),
                                                json_escape(&uri)
                                            ),
                                        );
                                    }
                                    Err(message) => {
                                        send_error(&mut out, &id, -32602, &message)
                                    }
                                }
                            }
                            _ => send_error(
                                &mut out,
                                &id,
                                -32602,
                                "rename is only supported for top-level declarations (fn/struct/enum/trait/const/type) in this file",
                            ),
                        }
                    }
                }
            }
            "textDocument/formatting" => {
                let id = id.unwrap_or(Json::Num("1".into()));
                let uri = params
                    .get("textDocument")
                    .and_then(|d| d.get("uri"))
                    .and_then(|u| u.as_str())
                    .unwrap_or_default()
                    .to_string();
                let source = docs.get(&uri).cloned().unwrap_or_default();
                match parse_doc(&source) {
                    None => send_error(
                        &mut out,
                        &id,
                        -32602,
                        "cannot format: the document does not parse",
                    ),
                    Some(prog) if prog.meta_expanded => {
                        send_error(&mut out, &id, -32602, crate::fmt::META_REFUSAL)
                    }
                    Some(prog) => {
                        let formatted = crate::fmt::format_program_with_source(&prog, &source);
                        let result = if formatted == source {
                            "[]".to_string()
                        } else {
                            let end = if source.ends_with('\n') || source.is_empty() {
                                (source.matches('\n').count(), 0)
                            } else {
                                let last = source.lines().last().unwrap_or("");
                                (
                                    source.lines().count() - 1,
                                    last.chars().map(|c| c.len_utf16()).sum(),
                                )
                            };
                            format!(
                                "[{{\"range\":{},\"newText\":\"{}\"}}]",
                                range_json((0, 0), end),
                                json_escape(&formatted)
                            )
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
            }
            "textDocument/semanticTokens/full" | "textDocument/semanticTokens/range" => {
                let id = id.unwrap_or(Json::Num("1".into()));
                let uri = params
                    .get("textDocument")
                    .and_then(|d| d.get("uri"))
                    .and_then(|u| u.as_str())
                    .unwrap_or_default()
                    .to_string();
                let source = docs.get(&uri).cloned().unwrap_or_default();
                let range = if method.ends_with("/range") {
                    let r = params.get("range");
                    let lo = r
                        .and_then(|r| r.get("start"))
                        .and_then(|p| p.get("line"))
                        .and_then(|v| v.as_usize())
                        .unwrap_or(0);
                    let hi = r
                        .and_then(|r| r.get("end"))
                        .and_then(|p| p.get("line"))
                        .and_then(|v| v.as_usize())
                        .unwrap_or(usize::MAX);
                    Some((lo, hi))
                } else {
                    None
                };
                let data = semantic_tokens(&source, range)
                    .iter()
                    .map(|n| n.to_string())
                    .collect::<Vec<_>>()
                    .join(",");
                send(
                    &mut out,
                    &format!(
                        "{{\"jsonrpc\":\"2.0\",\"id\":{},\"result\":{{\"data\":[{data}]}}}}",
                        id.to_compact()
                    ),
                );
            }
            "workspace/symbol" => {
                let id = id.unwrap_or(Json::Num("1".into()));
                let query = params
                    .get("query")
                    .and_then(|q| q.as_str())
                    .unwrap_or_default()
                    .to_lowercase();
                let mut found: Vec<String> = Vec::new();
                let mut uris: Vec<&String> = docs.keys().collect();
                uris.sort();
                for uri in uris {
                    let source = &docs[uri];
                    fn collect(
                        syms: &[Symbol],
                        uri: &str,
                        query: &str,
                        container: Option<&str>,
                        found: &mut Vec<String>,
                    ) {
                        for sym in syms {
                            if query.is_empty() || sym.name.to_lowercase().contains(query) {
                                let container_json = match container {
                                    Some(c) => format!(",\"containerName\":\"{}\"", json_escape(c)),
                                    None => String::new(),
                                };
                                found.push(format!(
                                    "{{\"name\":\"{}\",\"kind\":{},\"location\":{{\"uri\":\"{}\",\"range\":{}}}{}}}",
                                    json_escape(&sym.name),
                                    sym.kind,
                                    json_escape(uri),
                                    range_json(sym.selection.0, sym.selection.1),
                                    container_json
                                ));
                            }
                            collect(&sym.children, uri, query, Some(&sym.name), found);
                        }
                    }
                    collect(&document_symbols(source), uri, &query, None, &mut found);
                }
                send(
                    &mut out,
                    &format!(
                        "{{\"jsonrpc\":\"2.0\",\"id\":{},\"result\":[{}]}}",
                        id.to_compact(),
                        found.join(",")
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

// ---- document symbols / references / rename / formatting /
// semantic tokens (tools wave). All single-file, over the editor
// buffer; see the module docs for the honest scope. ----

use crate::ast::{Item, Program};
use crate::diag::Span;
use crate::lexer::Tok;

type Pos = (usize, usize); // (0-based line, UTF-16 character)

fn pos_json(p: Pos) -> String {
    format!("{{\"line\":{},\"character\":{}}}", p.0, p.1)
}

fn range_json(start: Pos, end: Pos) -> String {
    format!(
        "{{\"start\":{},\"end\":{}}}",
        pos_json(start),
        pos_json(end)
    )
}

/// LSP position of a 1-based (line, char col) span.
fn span_pos(source: &str, span: Span) -> Pos {
    let line = span.line.saturating_sub(1);
    let text = source.lines().nth(line).unwrap_or("");
    (line, utf16_col(text, span.col))
}

fn span_end_pos(source: &str, span: Span, text: &str) -> Pos {
    let (line, col) = span_pos(source, span);
    (
        line,
        col + text.chars().map(|c| c.len_utf16()).sum::<usize>(),
    )
}

fn parse_doc(source: &str) -> Option<Program> {
    let toks = crate::lexer::lex(source).ok()?;
    crate::parser::Parser::new(toks).parse_program().ok()
}

fn tokens_of(source: &str) -> Vec<crate::lexer::Token> {
    crate::lexer::lex(source).unwrap_or_default()
}

/// Span of the first identifier token `name` at or after `from`:
/// the declaration-name token for an item/method starting at
/// `from` (the name is the first such identifier in every
/// declaration form).
fn name_token_span(source: &str, name: &str, from: Span) -> Option<Span> {
    tokens_of(source).into_iter().find_map(|t| match &t.tok {
        Tok::Ident(n) if n == name && (t.span.line, t.span.col) >= (from.line, from.col) => {
            Some(t.span)
        }
        _ => None,
    })
}

/// End position of a declaration starting at `span`: after its
/// matching `}` for braced declarations, after `;` for
/// const/type/import/trait-method declarations.
fn decl_end_pos(source: &str, span: Span, braced: bool) -> Pos {
    let toks = tokens_of(source);
    let mut i = toks
        .iter()
        .position(|t| (t.span.line, t.span.col) >= (span.line, span.col))
        .unwrap_or(toks.len());
    if braced {
        // Find the opening brace, then its match. Braces inside
        // strings/comments never become tokens, so depth is exact.
        let mut depth = 0usize;
        while i < toks.len() {
            match toks[i].tok {
                Tok::LBrace => depth += 1,
                Tok::RBrace => {
                    depth -= 1;
                    if depth == 0 {
                        return span_end_pos(source, toks[i].span, "}");
                    }
                }
                Tok::Eof => break,
                _ => {}
            }
            i += 1;
        }
    } else {
        while i < toks.len() {
            if toks[i].tok == Tok::Semi {
                return span_end_pos(source, toks[i].span, ";");
            }
            if toks[i].tok == Tok::Eof {
                break;
            }
            i += 1;
        }
    }
    // Fallback: end of the declaration line.
    let line = span.line.saturating_sub(1);
    let text = source.lines().nth(line).unwrap_or("");
    (line, text.chars().map(|c| c.len_utf16()).sum())
}

fn detail_line(source: &str, span: Span) -> String {
    let text = source
        .lines()
        .nth(span.line.saturating_sub(1))
        .unwrap_or("")
        .trim()
        .trim_end_matches('{')
        .trim();
    text.chars().take(120).collect()
}

struct Symbol {
    name: String,
    detail: String,
    kind: u32,
    range: (Pos, Pos),
    selection: (Pos, Pos),
    children: Vec<Symbol>,
}

impl Symbol {
    fn to_json(&self) -> String {
        let children = if self.children.is_empty() {
            String::new()
        } else {
            format!(
                ",\"children\":[{}]",
                self.children
                    .iter()
                    .map(|c| c.to_json())
                    .collect::<Vec<_>>()
                    .join(",")
            )
        };
        format!(
            "{{\"name\":\"{}\",\"detail\":\"{}\",\"kind\":{},\"range\":{},\"selectionRange\":{}{}}}",
            json_escape(&self.name),
            json_escape(&self.detail),
            self.kind,
            range_json(self.range.0, self.range.1),
            range_json(self.selection.0, self.selection.1),
            children
        )
    }
}

fn leaf_symbol(
    source: &str,
    name: &str,
    detail: String,
    kind: u32,
    span: Span,
    braced: bool,
) -> Symbol {
    let name_span = name_token_span(source, name, span).unwrap_or(span);
    Symbol {
        name: name.to_string(),
        detail,
        kind,
        range: (span_pos(source, span), decl_end_pos(source, span, braced)),
        selection: (
            span_pos(source, name_span),
            span_end_pos(source, name_span, name),
        ),
        children: Vec::new(),
    }
}

fn method_symbol(source: &str, f: &crate::ast::FnDecl) -> Symbol {
    leaf_symbol(
        source,
        &f.name,
        detail_line(source, f.span),
        6,
        f.span,
        true,
    )
}

/// Hierarchical document symbols from the expanded AST.
/// SymbolKind: Struct=23, Enum=10, Interface=11, Function=12,
/// Constant=14, Method=6, Field=8, EnumMember=22, Class=5.
fn document_symbols(source: &str) -> Vec<Symbol> {
    let Some(prog) = parse_doc(source) else {
        return Vec::new();
    };
    // A `class` desugars to struct + impl sharing span and name:
    // merge the impl's methods into the struct symbol.
    let class_impls: Vec<usize> = prog
        .items
        .iter()
        .enumerate()
        .filter_map(|(i, item)| match item {
            Item::Impl(im)
                if prog.items.iter().any(|other| {
                    matches!(other, Item::Struct(s)
                        if s.name == im.type_name && s.span == im.span)
                }) =>
            {
                Some(i)
            }
            _ => None,
        })
        .collect();
    let mut out: Vec<Symbol> = Vec::new();
    for (i, item) in prog.items.iter().enumerate() {
        match item {
            Item::Import(_, _) => {}
            Item::Fn(f) => {
                if !f.name.starts_with('$') {
                    out.push(leaf_symbol(
                        source,
                        &f.name,
                        detail_line(source, f.span),
                        12,
                        f.span,
                        true,
                    ));
                }
            }
            Item::Struct(s) => {
                let mut sym = leaf_symbol(
                    source,
                    &s.name,
                    detail_line(source, s.span),
                    23,
                    s.span,
                    true,
                );
                for (name, ty, span) in &s.fields {
                    sym.children.push(leaf_symbol(
                        source,
                        name,
                        crate::fmt::ty(ty),
                        8,
                        *span,
                        false,
                    ));
                }
                for &j in &class_impls {
                    if let Item::Impl(im) = &prog.items[j] {
                        if im.type_name == s.name && im.span == s.span {
                            for m in &im.methods {
                                if !m.name.starts_with('$') {
                                    sym.children.push(method_symbol(source, m));
                                }
                            }
                            sym.range.1 = decl_end_pos(source, im.span, true);
                        }
                    }
                }
                out.push(sym);
            }
            Item::Enum(e) => {
                let mut sym = leaf_symbol(
                    source,
                    &e.name,
                    detail_line(source, e.span),
                    10,
                    e.span,
                    true,
                );
                for (name, payload, span) in &e.variants {
                    let detail = if payload.is_empty() {
                        String::new()
                    } else {
                        format!(
                            "({})",
                            payload
                                .iter()
                                .map(crate::fmt::ty)
                                .collect::<Vec<_>>()
                                .join(", ")
                        )
                    };
                    sym.children
                        .push(leaf_symbol(source, name, detail, 22, *span, false));
                }
                out.push(sym);
            }
            Item::Const(c) => {
                if !c.name.starts_with('$') {
                    out.push(leaf_symbol(
                        source,
                        &c.name,
                        detail_line(source, c.span),
                        14,
                        c.span,
                        false,
                    ));
                }
            }
            Item::TypeAlias(a) => {
                out.push(leaf_symbol(
                    source,
                    &a.name,
                    detail_line(source, a.span),
                    5,
                    a.span,
                    false,
                ));
            }
            Item::Trait(t) => {
                let mut sym = leaf_symbol(
                    source,
                    &t.name,
                    detail_line(source, t.span),
                    11,
                    t.span,
                    true,
                );
                for m in &t.methods {
                    sym.children.push(leaf_symbol(
                        source,
                        &m.name,
                        detail_line(source, m.span),
                        6,
                        m.span,
                        false,
                    ));
                }
                out.push(sym);
            }
            Item::Class(c) => {
                let mut sym = leaf_symbol(
                    source,
                    &c.name,
                    detail_line(source, c.span),
                    5,
                    c.span,
                    true,
                );
                for field in &c.fields {
                    sym.children.push(leaf_symbol(
                        source,
                        &field.name,
                        format!("{} {}", field.vis.keyword(), crate::fmt::ty(&field.ty)),
                        8,
                        field.span,
                        false,
                    ));
                }
                for method in &c.methods {
                    let decl = &method.decl;
                    if let Some(prop) = decl
                        .name
                        .strip_prefix("$get$")
                        .or_else(|| decl.name.strip_prefix("$set$"))
                    {
                        sym.children.push(leaf_symbol(
                            source,
                            prop,
                            detail_line(source, decl.span),
                            7,
                            decl.span,
                            false,
                        ));
                    } else if !decl.name.starts_with('$') {
                        sym.children.push(method_symbol(source, decl));
                    }
                }
                out.push(sym);
            }
            Item::Impl(im) => {
                if class_impls.contains(&i) {
                    continue;
                }
                let label = match &im.trait_name {
                    Some(t) => format!("impl {t} for {}", im.type_name),
                    None => format!("impl {}", im.type_name),
                };
                let name_span = name_token_span(source, &im.type_name, im.span).unwrap_or(im.span);
                let mut sym = Symbol {
                    name: label,
                    detail: detail_line(source, im.span),
                    kind: 5,
                    range: (
                        span_pos(source, im.span),
                        decl_end_pos(source, im.span, true),
                    ),
                    selection: (
                        span_pos(source, name_span),
                        span_end_pos(source, name_span, &im.type_name),
                    ),
                    children: Vec::new(),
                };
                for m in &im.methods {
                    if !m.name.starts_with('$') {
                        sym.children.push(method_symbol(source, m));
                    }
                }
                out.push(sym);
            }
        }
    }
    out
}

/// Top-level declarations usable for references/rename:
/// (name, SymbolKind, declaration-name span, detail line).
fn top_level_decls(source: &str) -> Vec<(String, u32, Span, String)> {
    let Some(prog) = parse_doc(source) else {
        return Vec::new();
    };
    let mut out = Vec::new();
    for item in &prog.items {
        let (name, kind, span) = match item {
            Item::Fn(f) => (&f.name, 12, f.span),
            Item::Struct(s) => (&s.name, 23, s.span),
            Item::Enum(e) => (&e.name, 10, e.span),
            Item::Const(c) => (&c.name, 14, c.span),
            Item::Trait(t) => (&t.name, 11, t.span),
            Item::TypeAlias(a) => (&a.name, 5, a.span),
            Item::Class(c) => (&c.name, 5, c.span),
            Item::Import(_, _) | Item::Impl(_) => continue,
        };
        if name.starts_with('$') {
            continue;
        }
        if let Some(name_span) = name_token_span(source, name, span) {
            out.push((name.clone(), kind, name_span, detail_line(source, span)));
        }
    }
    out
}

/// Word at an LSP position plus its range.
fn word_range_at(source: &str, line: usize, character_utf16: usize) -> Option<(String, Pos, Pos)> {
    let text = source.lines().nth(line)?;
    let chars: Vec<char> = text.chars().collect();
    if chars.is_empty() {
        return None;
    }
    let is_word = |c: char| c.is_alphanumeric() || c == '_';
    let mut idx = char_index_at_utf16(text, character_utf16).min(chars.len() - 1);
    if !is_word(chars[idx]) {
        if idx > 0 && is_word(chars[idx - 1]) {
            idx -= 1;
        } else {
            return None;
        }
    }
    let mut start = idx;
    while start > 0 && is_word(chars[start - 1]) {
        start -= 1;
    }
    let mut end = idx;
    while end + 1 < chars.len() && is_word(chars[end + 1]) {
        end += 1;
    }
    let word: String = chars[start..=end].iter().collect();
    let start16: usize = chars[..start].iter().map(|c| c.len_utf16()).sum();
    let width16: usize = word.chars().map(|c| c.len_utf16()).sum();
    Some((word, (line, start16), (line, start16 + width16)))
}

/// Token-based occurrences of a top-level name in this file.
/// Excludes member accesses (`.name`, `Type::name`), field /
/// named-argument / label positions (`name:`), other declarations
/// of the same name, and local `let`/`var` bindings of it.
/// Strings and comments never produce tokens, so they never match.
fn occurrences(
    source: &str,
    name: &str,
    decl_name_span: Span,
    include_declaration: bool,
) -> Vec<(Pos, Pos)> {
    let toks = tokens_of(source);
    let mut out = Vec::new();
    for (i, t) in toks.iter().enumerate() {
        if !matches!(&t.tok, Tok::Ident(n) if n == name) {
            continue;
        }
        if t.span == decl_name_span {
            if include_declaration {
                out.push((span_pos(source, t.span), span_end_pos(source, t.span, name)));
            }
            continue;
        }
        let prev = if i > 0 { Some(&toks[i - 1].tok) } else { None };
        let next = toks.get(i + 1).map(|t| &t.tok);
        match prev {
            Some(Tok::Dot) | Some(Tok::ColonColon) => continue,
            Some(Tok::Let) | Some(Tok::Var) => continue,
            Some(
                Tok::Fn
                | Tok::Struct
                | Tok::Enum
                | Tok::Const
                | Tok::Trait
                | Tok::Interface
                | Tok::Class
                | Tok::Type,
            ) => continue,
            _ => {}
        }
        if next == Some(&Tok::Colon) {
            continue;
        }
        out.push((span_pos(source, t.span), span_end_pos(source, t.span, name)));
    }
    out
}

const RESERVED: &[&str] = &[
    "actor",
    "module",
    "pub",
    "unsafe",
    "throws",
    "try",
    "class",
    "interface",
    "macro",
    "generator",
    "get",
    "set",
    "self",
    "Self",
    "result",
];

fn valid_new_name(name: &str, source: &str, old: &str) -> Result<(), String> {
    let mut chars = name.chars();
    match chars.next() {
        Some(c) if c.is_alphabetic() || c == '_' => {}
        _ => return Err(format!("`{name}` is not a valid YEV identifier")),
    }
    if !chars.all(|c| c.is_alphanumeric() || c == '_') {
        return Err(format!("`{name}` is not a valid YEV identifier"));
    }
    if KEYWORDS.contains(&name) || RESERVED.contains(&name) {
        return Err(format!(
            "`{name}` is a YEV keyword and cannot be used as a name"
        ));
    }
    if BUILTINS.contains(&name) {
        return Err(format!(
            "`{name}` is a YEV builtin and cannot be redeclared"
        ));
    }
    if name != old && top_level_decls(source).iter().any(|(n, _, _, _)| n == name) {
        return Err(format!(
            "`{name}` is already declared at the top level of this file"
        ));
    }
    Ok(())
}

/// Semantic-token legend indices (must match `initialize`):
/// 0 keyword, 1 function, 2 type, 3 variable, 4 property,
/// 5 enumMember, 6 string, 7 number; modifiers 1=declaration,
/// 2=readonly.
fn semantic_tokens(source: &str, range: Option<(usize, usize)>) -> Vec<u32> {
    let toks = tokens_of(source);
    let decls = top_level_decls(source);
    let type_names: Vec<&str> = decls
        .iter()
        .filter(|(_, k, _, _)| matches!(k, 23 | 10 | 11 | 5))
        .map(|(n, _, _, _)| n.as_str())
        .collect();
    let fn_names: Vec<&str> = decls
        .iter()
        .filter(|(_, k, _, _)| *k == 12)
        .map(|(n, _, _, _)| n.as_str())
        .collect();
    let const_names: Vec<&str> = decls
        .iter()
        .filter(|(_, k, _, _)| *k == 14)
        .map(|(n, _, _, _)| n.as_str())
        .collect();
    let decl_spans: Vec<Span> = decls.iter().map(|(_, _, s, _)| *s).collect();

    // (line0, utf16 col, utf16 length, type, modifiers)
    let mut found: Vec<(usize, usize, usize, u32, u32)> = Vec::new();
    for (i, t) in toks.iter().enumerate() {
        let line0 = t.span.line.saturating_sub(1);
        if let Some((lo, hi)) = range {
            if line0 < lo || line0 > hi {
                continue;
            }
        }
        let prev = if i > 0 { Some(&toks[i - 1].tok) } else { None };
        let next = toks.get(i + 1).map(|t| &t.tok);
        let (len_text, ty, mods): (String, u32, u32) = match &t.tok {
            Tok::Ident(name) => {
                let is_decl = decl_spans.contains(&t.span);
                let decl_mod = if is_decl { 1 } else { 0 };
                if prev == Some(&Tok::Dot) {
                    if next == Some(&Tok::LParen) {
                        (name.clone(), 1, 0)
                    } else {
                        (name.clone(), 4, 0)
                    }
                } else if prev == Some(&Tok::ColonColon) {
                    // `Type::Variant(...)` is an enum member even
                    // with a payload; `Type::method(...)` is a call.
                    if next == Some(&Tok::LParen)
                        && !name.chars().next().is_some_and(|c| c.is_uppercase())
                    {
                        (name.clone(), 1, 0)
                    } else {
                        (name.clone(), 5, 0)
                    }
                } else if const_names.contains(&name.as_str()) {
                    (name.clone(), 3, decl_mod | 2)
                } else if fn_names.contains(&name.as_str())
                    || BUILTINS.contains(&name.as_str())
                    || next == Some(&Tok::LParen)
                    || next == Some(&Tok::Bang)
                {
                    (name.clone(), 1, decl_mod)
                } else if type_names.contains(&name.as_str())
                    || name.chars().next().is_some_and(|c| c.is_uppercase())
                {
                    (name.clone(), 2, decl_mod)
                } else {
                    (name.clone(), 3, decl_mod)
                }
            }
            Tok::Str(_) | Tok::Interp(_) => (scan_literal(source, t.span), 6, 0),
            Tok::Int(_) | Tok::Float(_) | Tok::Num(_) | Tok::IntMag(..) => {
                // Char/byte literals scan as literals, suffixed
                // numbers as numbers.
                let rest = source_at(source, t.span);
                if rest.starts_with('\'') || rest.starts_with("b'") {
                    (scan_char_literal(source, t.span), 6, 0)
                } else {
                    (scan_number(source, t.span), 7, 0)
                }
            }
            Tok::Fn
            | Tok::Struct
            | Tok::Enum
            | Tok::Const
            | Tok::Let
            | Tok::Var
            | Tok::If
            | Tok::Else
            | Tok::While
            | Tok::For
            | Tok::In
            | Tok::Return
            | Tok::Break
            | Tok::Continue
            | Tok::Match
            | Tok::Mut
            | Tok::Import
            | Tok::Loop
            | Tok::Impl
            | Tok::Type
            | Tok::Trait
            | Tok::Class
            | Tok::Interface
            | Tok::Async
            | Tok::Await
            | Tok::Defer
            | Tok::Select
            | Tok::Guard
            | Tok::True
            | Tok::False => (scan_word(source, t.span), 0, 0),
            _ => continue,
        };
        let len16: usize = len_text.chars().map(|c| c.len_utf16()).sum();
        if len16 == 0 {
            continue;
        }
        let (_, col16) = span_pos(source, t.span);
        found.push((line0, col16, len16, ty, mods));
    }
    // Delta encoding per the LSP specification.
    let mut data = Vec::with_capacity(found.len() * 5);
    let (mut prev_line, mut prev_col) = (0usize, 0usize);
    for (line, col, len, ty, mods) in found {
        let d_line = line - prev_line;
        let d_col = if d_line == 0 { col - prev_col } else { col };
        data.extend_from_slice(&[d_line as u32, d_col as u32, len as u32, ty, mods]);
        prev_line = line;
        prev_col = col;
    }
    data
}

fn source_at(source: &str, span: Span) -> String {
    let line = source
        .lines()
        .nth(span.line.saturating_sub(1))
        .unwrap_or("");
    line.chars().skip(span.col.saturating_sub(1)).collect()
}

fn scan_word(source: &str, span: Span) -> String {
    source_at(source, span)
        .chars()
        .take_while(|c| c.is_alphanumeric() || *c == '_')
        .collect()
}

fn scan_number(source: &str, span: Span) -> String {
    let rest = source_at(source, span);
    let chars: Vec<char> = rest.chars().collect();
    let mut out = String::new();
    let mut i = 0;
    while i < chars.len() {
        let c = chars[i];
        if c.is_alphanumeric()
            || c == '_'
            || (c == '.' && chars.get(i + 1).is_some_and(|n| n.is_ascii_digit()))
            || ((c == '+' || c == '-') && out.ends_with(['e', 'E']))
        {
            out.push(c);
            i += 1;
        } else {
            break;
        }
    }
    out
}

fn scan_char_literal(source: &str, span: Span) -> String {
    let rest = source_at(source, span);
    let chars: Vec<char> = rest.chars().collect();
    let mut out = String::new();
    let mut i = 0;
    if chars.get(i) == Some(&'b') {
        out.push('b');
        i += 1;
    }
    if chars.get(i) != Some(&'\'') {
        return out;
    }
    out.push('\'');
    i += 1;
    while i < chars.len() {
        let c = chars[i];
        out.push(c);
        i += 1;
        if c == '\\' && i < chars.len() {
            out.push(chars[i]);
            i += 1;
        } else if c == '\'' {
            break;
        }
    }
    out
}

fn scan_literal(source: &str, span: Span) -> String {
    let rest = source_at(source, span);
    let chars: Vec<char> = rest.chars().collect();
    let mut out = String::new();
    let mut i = 0;
    if chars.get(i) == Some(&'f') {
        out.push('f');
        i += 1;
    }
    if chars.get(i) != Some(&'"') {
        return out;
    }
    out.push('"');
    i += 1;
    while i < chars.len() {
        let c = chars[i];
        out.push(c);
        i += 1;
        if c == '\\' && i < chars.len() {
            out.push(chars[i]);
            i += 1;
        } else if c == '"' {
            break;
        }
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    const SRC: &str = "struct Point { x: Int, y: Int }\n\
        const LIMIT: Int = 10;\n\
        fn norm(p: Point) -> Int { return p.x + LIMIT; }\n\
        fn main() -> Int {\n\
        \x20   let s: String = \"norm LIMIT\";\n\
        \x20   // norm in a comment\n\
        \x20   println(norm(Point { x: 1, y: 2 }));\n\
        \x20   return 0;\n\
        }\n";

    #[test]
    fn symbols_have_children_and_selection() {
        let syms = document_symbols(SRC);
        let names: Vec<&str> = syms.iter().map(|s| s.name.as_str()).collect();
        assert_eq!(names, ["Point", "LIMIT", "norm", "main"]);
        assert_eq!(syms[0].children.len(), 2);
        assert_eq!(syms[0].children[0].name, "x");
        // selectionRange of `norm` is its name token on line 2.
        assert_eq!(syms[2].selection, ((2, 3), (2, 7)));
    }

    #[test]
    fn occurrences_exclude_strings_comments_and_members() {
        let decls = top_level_decls(SRC);
        let norm = decls.iter().find(|(n, _, _, _)| n == "norm").unwrap();
        let occ = occurrences(SRC, "norm", norm.2, true);
        // declaration + the one call; not the string or comment.
        assert_eq!(occ.len(), 2);
        let limit = decls.iter().find(|(n, _, _, _)| n == "LIMIT").unwrap();
        assert_eq!(occurrences(SRC, "LIMIT", limit.2, false).len(), 1);
    }

    #[test]
    fn rename_validation() {
        assert!(valid_new_name("norm2", SRC, "norm").is_ok());
        assert!(valid_new_name("fn", SRC, "norm").is_err());
        assert!(valid_new_name("println", SRC, "norm").is_err());
        assert!(valid_new_name("Point", SRC, "norm").is_err());
        assert!(valid_new_name("9x", SRC, "norm").is_err());
        assert!(valid_new_name("norm", SRC, "norm").is_ok());
    }

    #[test]
    fn semantic_tokens_delta_decode() {
        let data = semantic_tokens(SRC, None);
        assert_eq!(data.len() % 5, 0);
        assert!(!data.is_empty());
        // First token: `struct` keyword at (0,0), length 6, type 0.
        assert_eq!(&data[..5], &[0, 0, 6, 0, 0]);
        // Decode: positions must be non-decreasing.
        let (mut line, mut col) = (0u32, 0u32);
        for chunk in data.chunks(5) {
            if chunk[0] == 0 {
                col += chunk[1];
            } else {
                line += chunk[0];
                col = chunk[1];
            }
            assert!(chunk[2] > 0 && chunk[3] < 8);
            let _ = col;
        }
        assert!(line >= 7);
    }
}
