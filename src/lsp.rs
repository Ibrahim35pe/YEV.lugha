//! YEV Studio foundation (M9): Language Server Protocol over stdio.
//! Supports the initialize handshake (requests before it are
//! refused), shutdown/exit, textDocument/didOpen + didChange
//! (incremental sync, stale versions ignored) + didClose +
//! didSave with publishDiagnostics (with document version) from
//! the real YEV checker on the editor buffer, hover, definition,
//! declaration, type definition, implementation, context-aware
//! completion (members after `.`, variants after `::`, import
//! paths, nothing inside strings/comments), signature help,
//! document/workspace symbols (workspace symbols also scan the
//! workspace folders on disk), references, rename (with
//! prepareRename), document highlight, folding ranges, document
//! links for imports, inlay hints (parameter names and inferred
//! `let` types), code actions (format-all plus unknown-name
//! quick fixes), document formatting, and semantic tokens
//! (full and range, including comments and parameters).
//! Positions are UTF-16 code units, per the LSP specification;
//! the negotiated `positionEncoding` is declared as utf-16.
//! Lint warnings are published as severity-2 diagnostics only
//! when the client opts in with
//! `initializationOptions: {"lintDiagnostics": true}`.
//!
//! Honest scope: hover/definition resolve top-level
//! declarations, locals/parameters (scope-aware, so a shadowing
//! local wins), fields/methods/variants when the receiver type
//! is known from an annotation, `self`, or inference beyond
//! annotations (initializer, field/method/index/call chains,
//! for-each element, match payload; or the member name is
//! unique in the file), and top-level declarations in directly
//! imported files. References/rename cover top-level
//! declarations, locals, and members -- unique-named ones
//! by name, same-named members of different types by
//! receiver-type attribution (closure batch 13), so
//! renaming `A.x` never touches `B.x`; they are token-based so
//! strings and comments never match, member accesses are
//! excluded from top-level renames, and occurrences shadowed
//! by a local binding are excluded. References/rename also
//! cross files: the declaring file plus open/workspace files
//! that import it. Range formatting formats the selected
//! lines only (a line-count-changing hunk that intersects
//! the selection is returned whole); formatting honors
//! `FormattingOptions` (tabSize, insertSpaces,
//! trimTrailingWhitespace, insertFinalNewline,
//! trimFinalNewlines) and keeps a CRLF document's newline
//! convention. Call/type hierarchy are implemented; a
//! debugger is not. Symbols come from the expanded AST, so
//! a `class` appears as its struct with methods merged in, and
//! `@derive` methods may appear under their impl. Formatting
//! uses a source-preserving parse, so metaprogramming files
//! format as written instead of printing the expansion.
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
    fn as_i64(&self) -> Option<i64> {
        match self {
            Json::Num(n) => n.parse::<f64>().ok().map(|v| v as i64),
            _ => None,
        }
    }
    fn as_bool(&self) -> Option<bool> {
        match self {
            Json::Bool(b) => Some(*b),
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
    depth: usize,
    _marker: std::marker::PhantomData<&'a ()>,
}

impl JsonParser<'_> {
    fn parse(text: &str) -> Option<Json> {
        let mut p = JsonParser {
            chars: text.chars().collect(),
            pos: 0,
            depth: 0,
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
        if self.depth >= 64 {
            return None;
        }
        self.depth += 1;
        let result = self.value_inner();
        self.depth -= 1;
        result
    }
    fn value_inner(&mut self) -> Option<Json> {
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
/// Handles `file:///path`, `file://localhost/path` and
/// percent-encoded bytes (spaces, Arabic names, ...).
fn uri_to_path(uri: &str) -> String {
    let mut raw = uri.strip_prefix("file://").unwrap_or(uri);
    if let Some(rest) = raw.strip_prefix("localhost/") {
        raw = rest;
        // Re-add the leading slash consumed with the host.
        let decoded = percent_decode(&format!("/{raw}"));
        return decoded;
    }
    percent_decode(raw)
}

fn percent_decode(raw: &str) -> String {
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

/// Percent-encode a filesystem path as a file:// URI, so an
/// imported file with spaces or Arabic in its name gets the
/// same URI the editor would use for it.
fn path_to_uri(path: &str) -> String {
    let mut out = String::from("file://");
    for b in path.bytes() {
        match b {
            b'A'..=b'Z' | b'a'..=b'z' | b'0'..=b'9' | b'-' | b'.' | b'_' | b'~' | b'/' => {
                out.push(b as char)
            }
            _ => out.push_str(&format!("%{b:02X}")),
        }
    }
    out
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

/// Width (UTF-16 units) of the token starting at a 1-based char
/// column: identifiers/keywords/numbers get their full width so
/// the editor underlines the whole token, never splitting a
/// surrogate pair and never running past the end of the line.
fn diag_width(line_text: &str, char_col_1based: usize) -> usize {
    let chars: Vec<char> = line_text.chars().collect();
    let start = char_col_1based.saturating_sub(1);
    let Some(&first) = chars.get(start) else {
        return 0;
    };
    if first.is_alphanumeric() || first == '_' {
        let mut width = 0usize;
        for c in &chars[start..] {
            if c.is_alphanumeric() || *c == '_' {
                width += c.len_utf16();
            } else {
                break;
            }
        }
        width.max(1)
    } else {
        first.len_utf16()
    }
}

/// Diagnostics grouped by document URI (root first),
/// shared by push (publishDiagnostics) and pull
/// (textDocument/diagnostic, closure11) diagnostics.
fn diagnostic_groups(uri: &str, source: &str, lint: bool) -> Vec<(String, Vec<String>)> {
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
                path_to_uri(file)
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
            &file_source
        };
        let line_text = text.lines().nth(line).unwrap_or("");
        let col = utf16_col(line_text, d.span.col);
        let width = diag_width(line_text, d.span.col);
        let idx = ensure_group(&mut groups, &fd.file);
        groups[idx].2.push(format!(
            "{{\"range\":{{\"start\":{{\"line\":{line},\"character\":{col}}},\"end\":{{\"line\":{line},\"character\":{}}}}},\"severity\":1,\"code\":\"{}\",\"source\":\"yevc\",\"message\":\"{}\"}}",
            col + width,
            d.code,
            json_escape(&d.message)
        ));
    }
    // Opt-in lint warnings (severity 2) on a clean check, from
    // the same linter as `yevc lint`, over this file's AST.
    if lint && errors.is_empty() {
        if let Some(prog) = parse_doc(source) {
            let idx = ensure_group(&mut groups, &path);
            for w in crate::tools::lint(&prog) {
                let line = w.line.saturating_sub(1);
                let line_text = source.lines().nth(line).unwrap_or("");
                let col = utf16_col(line_text, w.col);
                let width = diag_width(line_text, w.col).max(1);
                groups[idx].2.push(format!(
                    "{{\"range\":{{\"start\":{{\"line\":{line},\"character\":{col}}},\"end\":{{\"line\":{line},\"character\":{}}}}},\"severity\":2,\"code\":\"lint\",\"source\":\"yev-lint\",\"message\":\"{}\"}}",
                    col + width,
                    json_escape(&w.message)
                ));
            }
        }
    }
    groups
        .into_iter()
        .map(|(_, group_uri, diags)| (group_uri, diags))
        .collect()
}

fn publish_diagnostics(
    out: &mut impl Write,
    uri: &str,
    source: &str,
    version: Option<i64>,
    lint: bool,
) -> Vec<String> {
    let groups = diagnostic_groups(uri, source, lint);
    let version_json = match version {
        Some(v) => format!(",\"version\":{v}"),
        None => String::new(),
    };
    let mut published = Vec::new();
    for (group_uri, diags) in groups {
        published.push(group_uri.clone());
        // The version belongs to the root document only.
        let empty = String::new();
        let v = if group_uri == uri {
            &version_json
        } else {
            &empty
        };
        send(
            out,
            &format!(
                "{{\"jsonrpc\":\"2.0\",\"method\":\"textDocument/publishDiagnostics\",\"params\":{{\"uri\":\"{}\"{v},\"diagnostics\":[{}]}}}}",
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
    version: Option<i64>,
    lint: bool,
) {
    let now = publish_diagnostics(out, uri, source, version, lint);
    if let Some(before) = published.get(uri) {
        for old in before {
            if !now.contains(old) {
                // Do not clear a file another open document still
                // publishes diagnostics for.
                let still_used = published
                    .iter()
                    .any(|(owner, uris)| owner != uri && uris.contains(old));
                if !still_used {
                    publish_empty(out, old);
                }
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

/// Word at an LSP position (line, UTF-16 character). Empty
/// when the cursor is not on or immediately after a word —
/// a position past the end of the line or in whitespace must
/// not resolve to whatever word happens to be last on the line.
fn word_at(source: &str, line: usize, character_utf16: usize) -> String {
    word_range_at(source, line, character_utf16)
        .map(|(w, _, _)| w)
        .unwrap_or_default()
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
    "monotonic_ms",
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
    "toInt128",
    "toUInt128",
    "toFloat16",
    "toChar",
    "to_string",
    "debug_render",
    "char_string",
    "tcp_connect",
    "tcp_listen",
    "tcp_accept",
    "tcp_send",
    "tcp_recv",
    "tcp_close",
    "udp_bind",
    "udp_connect",
    "udp_send",
    "udp_send_to",
    "udp_recv",
    "udp_recv_from",
    "udp_peer_host",
    "udp_peer_port",
    "udp_close",
    "udp_local_port",
    "tcp_set_timeout",
    "udp_set_timeout",
    "net_resolve",
    "net_parse_ip",
    "net_last_error",
    "net_error_string",
    "net_hostname",
    "tcp_connect_timeout",
    "tcp_listen_addr",
    "tcp_listen6",
    "tcp_accept_timeout",
    "tcp_peer_host",
    "tcp_peer_port",
    "tcp_local_host",
    "tcp_local_port",
    "tcp_recv_n",
    "tcp_shutdown",
    "tcp_set_read_timeout",
    "tcp_set_write_timeout",
    "udp_set_read_timeout",
    "udp_set_write_timeout",
    "tcp_set_nodelay",
    "tcp_get_nodelay",
    "tcp_set_keepalive",
    "tcp_get_keepalive",
    "tcp_set_keepalive_params",
    "udp_bind_addr",
    "udp_bind6",
    "udp_bind_reuse_addr",
    "udp_local_host",
    "udp_disconnect",
    "udp_peek",
    "udp_set_broadcast",
    "udp_get_broadcast",
    "udp_set_ttl",
    "udp_set_ecn",
    "udp_get_ecn",
    "udp_set_recv_ecn",
    "udp_recv_from_ecn",
    "udp_last_recv_ecn",
    "udp_get_ttl",
    "udp_set_multicast_ttl",
    "udp_set_multicast_loop",
    "udp_join_multicast",
    "udp_leave_multicast",
    "sock_set_recv_buffer",
    "sock_set_send_buffer",
    "sock_get_recv_buffer",
    "sock_get_send_buffer",
    "sock_set_reuseaddr",
    "sock_get_reuseaddr",
    "net_clear_error",
    "net_idna_to_ascii",
    "net_dnssec_last_status",
    "net_search_domains",
    "tcp_connect_happy",
    "tcp_connect_start",
    "sock_connect_result",
    "tcp_connect_deadline",
    "tcp_accept_deadline",
    "sock_poll",
    "sock_poll_cancel",
    "net_cancel_new",
    "net_cancel_signal",
    "sock_set_nonblocking",
    "sock_get_nonblocking",
    "sock_set_read_deadline",
    "sock_set_write_deadline",
    "udp_shutdown",
    "udp_recv_trunc",
    "udp_last_datagram_len",
    "tcp_send_parts",
    "udp_send_parts",
    "udp_send_batch",
    "udp_recv_batch",
    "sock_set_reuseport",
    "sock_get_reuseport",
    "sock_set_v6only",
    "sock_get_v6only",
    "sock_set_linger",
    "sock_get_linger",
    "tcp_info",
    "tcp_set_quickack",
    "tcp_get_quickack",
    "tcp_set_cork",
    "udp_join_multicast_if",
    "udp_leave_multicast_if",
    "udp_join_source_multicast",
    "udp_leave_source_multicast",
    "udp_set_multicast_if",
    "udp_join_multicast6",
    "udp_leave_multicast6",
    "sock_family",
    "net_nss_hosts",
    "net_sort_addresses",
    "net_connect_errors",
    "sock_open",
    "sock_bind",
    "sock_listen",
    "sock_connect",
    "udp_recv_batch_from",
    "rename_file",
    "io_read_file",
    "io_read_range",
    "io_write_file",
    "io_append_file",
    "io_copy_file",
    "io_rename",
    "io_remove",
    "io_mkdir",
    "io_rmdir",
    "io_list_dir",
    "io_stat",
    "io_statvfs",
    "io_watch_open",
    "io_watch_next",
    "io_watch_close",
    "io_chmod",
    "io_open_rw",
    "io_pread",
    "io_pwrite",
    "io_lock_range",
    "io_unlock_range",
    "io_close_fd",
    "io_fsync_fd",
    "io_ftruncate",
    "io_thread_id",
    "proc_run",
    "io_process_run",
    "fsync_file",
    "fsync_dir",
    "list_dir",
    "is_dir",
    "is_symlink",
    "make_dir",
    "remove_dir",
    "file_try_lock",
    "file_unlock",
    "spawn",
    "channel",
    "cancel_token",
    "sleep_cancellable",
    "spawn_cancellable",
    "byte_string",
    "os_random",
    "float_bits",
    "float_from_bits",
    "downcast",
    "is_a",
    "class_name",
    "class_parent_name",
    "class_ancestors",
    "class_depth",
    "class_id",
    "class_is_abstract",
    "class_is_final",
    "class_is_sealed",
    "class_fields",
    "class_methods",
    "class_traits",
    "class_subclasses",
    "class_metadata",
];

struct Doc {
    text: String,
    version: Option<i64>,
}

fn param_uri(params: &Json) -> String {
    params
        .get("textDocument")
        .and_then(|d| d.get("uri"))
        .and_then(|u| u.as_str())
        .unwrap_or_default()
        .to_string()
}

fn param_position(params: &Json) -> (usize, usize) {
    let position = params.get("position");
    (
        position
            .and_then(|p| p.get("line"))
            .and_then(|v| v.as_usize())
            .unwrap_or(0),
        position
            .and_then(|p| p.get("character"))
            .and_then(|v| v.as_usize())
            .unwrap_or(0),
    )
}

fn send_result(out: &mut impl Write, id: &Json, result: &str) {
    send(
        out,
        &format!(
            "{{\"jsonrpc\":\"2.0\",\"id\":{},\"result\":{result}}}",
            id.to_compact()
        ),
    );
}

pub fn run() -> std::process::ExitCode {
    let stdin = std::io::stdin();
    let mut reader = stdin.lock();
    let mut out = std::io::stdout().lock();
    let mut docs: std::collections::HashMap<String, Doc> = std::collections::HashMap::new();
    let mut initialized = false;
    let mut shutdown = false;
    let mut roots: Vec<String> = Vec::new();
    let mut lint_diagnostics = false;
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
            if line.len() > 8192 {
                return std::process::ExitCode::from(1);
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
        // Refuse absurd frame sizes instead of allocating them.
        if len > 64 * 1024 * 1024 {
            return std::process::ExitCode::from(1);
        }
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
        // LSP lifecycle: nothing but `initialize` (and `exit`)
        // may be served before the handshake.
        if !initialized && method != "initialize" && method != "exit" {
            if let Some(id) = &id {
                send_error(
                    &mut out,
                    id,
                    -32002,
                    "server not initialized: send initialize first",
                );
            }
            continue;
        }
        let params = msg.get("params").cloned().unwrap_or(Json::Null);
        // Buffer texts by URI, for import resolution.
        let doc_texts = |docs: &std::collections::HashMap<String, Doc>| {
            docs.iter()
                .map(|(uri, doc)| (uri.clone(), doc.text.clone()))
                .collect::<std::collections::HashMap<String, String>>()
        };
        match method.as_str() {
            "initialize" => {
                let id = id.unwrap_or(Json::Num("1".into()));
                if initialized {
                    send_error(&mut out, &id, -32600, "server already initialized");
                    continue;
                }
                initialized = true;
                // Workspace roots for workspace/symbol disk scan.
                if let Some(Json::Arr(folders)) = params.get("workspaceFolders") {
                    for folder in folders {
                        if let Some(uri) = folder.get("uri").and_then(|u| u.as_str()) {
                            roots.push(uri_to_path(uri));
                        }
                    }
                }
                if roots.is_empty() {
                    if let Some(uri) = params.get("rootUri").and_then(|u| u.as_str()) {
                        roots.push(uri_to_path(uri));
                    } else if let Some(path) = params.get("rootPath").and_then(|u| u.as_str()) {
                        roots.push(path.to_string());
                    }
                }
                lint_diagnostics = params
                    .get("initializationOptions")
                    .and_then(|o| o.get("lintDiagnostics"))
                    .and_then(|v| v.as_bool())
                    .unwrap_or(false);
                send_result(
                    &mut out,
                    &id,
                    &format!(
                        "{{\"capabilities\":{{\"positionEncoding\":\"utf-16\",\"textDocumentSync\":{{\"openClose\":true,\"change\":2,\"save\":{{\"includeText\":true}}}},\"hoverProvider\":true,\"definitionProvider\":true,\"declarationProvider\":true,\"typeDefinitionProvider\":true,\"implementationProvider\":true,\"completionProvider\":{{\"triggerCharacters\":[\".\",\":\",\"\\\"\"]}},\"signatureHelpProvider\":{{\"triggerCharacters\":[\"(\",\",\"],\"retriggerCharacters\":[\",\"]}},\"documentSymbolProvider\":true,\"workspaceSymbolProvider\":true,\"referencesProvider\":true,\"renameProvider\":{{\"prepareProvider\":true}},\"documentHighlightProvider\":true,\"documentFormattingProvider\":true,\"diagnosticProvider\":{{\"interFileDependencies\":true,\"workspaceDiagnostics\":false}},\"documentRangeFormattingProvider\":true,\"selectionRangeProvider\":true,\"callHierarchyProvider\":true,\"typeHierarchyProvider\":true,\"codeLensProvider\":{{\"resolveProvider\":false}},\"documentOnTypeFormattingProvider\":{{\"firstTriggerCharacter\":\"\\n\",\"moreTriggerCharacter\":[\"}}\",\";\",\"{{\"]}},\"foldingRangeProvider\":true,\"documentLinkProvider\":{{\"resolveProvider\":false}},\"inlayHintProvider\":true,\"codeActionProvider\":{{\"codeActionKinds\":[\"quickfix\",\"source.formatAll\"]}},\"semanticTokensProvider\":{{\"legend\":{{\"tokenTypes\":[\"keyword\",\"function\",\"type\",\"variable\",\"property\",\"enumMember\",\"string\",\"number\",\"comment\",\"parameter\"],\"tokenModifiers\":[\"declaration\",\"readonly\"]}},\"full\":true,\"range\":true}}}},\"serverInfo\":{{\"name\":\"yev-lsp\",\"version\":\"{}\"}}}}",
                        crate::VERSION
                    ),
                );
            }
            "initialized" | "$/cancelRequest" | "$/setTrace" => {}
            "shutdown" => {
                shutdown = true;
                if let Some(id) = &id {
                    send_result(&mut out, id, "null");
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
                let uri = param_uri(&params);
                let source = doc
                    .and_then(|d| d.get("text"))
                    .and_then(|t| t.as_str())
                    .unwrap_or_default()
                    .to_string();
                let version = doc.and_then(|d| d.get("version")).and_then(|v| v.as_i64());
                docs.insert(
                    uri.clone(),
                    Doc {
                        text: source.clone(),
                        version,
                    },
                );
                publish_and_clear_stale(
                    &mut out,
                    &mut published,
                    &uri,
                    &source,
                    version,
                    lint_diagnostics,
                );
            }
            "textDocument/didChange" => {
                let uri = param_uri(&params);
                let version = params
                    .get("textDocument")
                    .and_then(|d| d.get("version"))
                    .and_then(|v| v.as_i64());
                // Ignore stale or replayed versions: applying a
                // ranged edit twice would corrupt the buffer.
                if let (Some(new), Some(old)) = (version, docs.get(&uri).and_then(|d| d.version)) {
                    if new <= old {
                        continue;
                    }
                }
                let mut source = docs.get(&uri).map(|d| d.text.clone()).unwrap_or_default();
                if let Some(Json::Arr(changes)) = params.get("contentChanges") {
                    for change in changes {
                        if let Some(next) = apply_change(&source, change) {
                            source = next;
                        }
                    }
                }
                docs.insert(
                    uri.clone(),
                    Doc {
                        text: source.clone(),
                        version: version.or_else(|| docs.get(&uri).and_then(|d| d.version)),
                    },
                );
                publish_and_clear_stale(
                    &mut out,
                    &mut published,
                    &uri,
                    &source,
                    version,
                    lint_diagnostics,
                );
            }
            "textDocument/didSave" => {
                let uri = param_uri(&params);
                let version = docs.get(&uri).and_then(|d| d.version);
                let source = params
                    .get("text")
                    .and_then(|t| t.as_str())
                    .map(|s| s.to_string())
                    .or_else(|| docs.get(&uri).map(|d| d.text.clone()))
                    .unwrap_or_default();
                docs.insert(
                    uri.clone(),
                    Doc {
                        text: source.clone(),
                        version,
                    },
                );
                publish_and_clear_stale(
                    &mut out,
                    &mut published,
                    &uri,
                    &source,
                    version,
                    lint_diagnostics,
                );
            }
            "textDocument/didClose" => {
                let uri = param_uri(&params);
                docs.remove(&uri);
                if let Some(uris) = published.remove(&uri) {
                    for old in &uris {
                        if old != &uri {
                            let still_used = published.values().any(|v| v.contains(old));
                            if !still_used {
                                publish_empty(&mut out, old);
                            }
                        }
                    }
                }
                publish_empty(&mut out, &uri);
            }
            "textDocument/hover"
            | "textDocument/definition"
            | "textDocument/declaration"
            | "textDocument/typeDefinition"
            | "textDocument/implementation" => {
                let id = id.unwrap_or(Json::Num("1".into()));
                let uri = param_uri(&params);
                let (line, character) = param_position(&params);
                let source = docs.get(&uri).map(|d| d.text.clone()).unwrap_or_default();
                let texts = doc_texts(&docs);
                let resolved = resolve_at(&source, &uri, &texts, line, character);
                match method.as_str() {
                    "textDocument/hover" => {
                        let result = match &resolved {
                            Some((_, start, end, r)) => {
                                let mut value = format!("```yev\n{}\n```", r.detail);
                                if r.uri.is_none() && !r.is_builtin {
                                    let docs_text = doc_comment(&source, r.name_span);
                                    if !docs_text.is_empty() {
                                        value.push_str("\n\n");
                                        value.push_str(&docs_text);
                                    }
                                }
                                format!(
                                    "{{\"contents\":{{\"kind\":\"markdown\",\"value\":\"{}\"}},\"range\":{}}}",
                                    json_escape(&value),
                                    range_json(*start, *end)
                                )
                            }
                            None => "null".to_string(),
                        };
                        send_result(&mut out, &id, &result);
                    }
                    "textDocument/definition" | "textDocument/declaration" => {
                        let result = match &resolved {
                            Some((_, _, _, r)) if !r.is_builtin => {
                                let target_source = r.target_source.as_deref().unwrap_or(&source);
                                let start = span_pos(target_source, r.name_span);
                                let end = span_end_pos(target_source, r.name_span, &r.name);
                                format!(
                                    "{{\"uri\":\"{}\",\"range\":{}}}",
                                    json_escape(r.uri.as_deref().unwrap_or(&uri)),
                                    range_json(start, end)
                                )
                            }
                            _ => "null".to_string(),
                        };
                        send_result(&mut out, &id, &result);
                    }
                    "textDocument/typeDefinition" => {
                        // The type of the resolved symbol (or the
                        // symbol itself when it is a type).
                        let type_name = resolved.as_ref().and_then(|(_, _, _, r)| {
                            if matches!(r.kind, 23 | 10 | 11 | 5) && r.is_top {
                                Some(r.name.clone())
                            } else {
                                r.ty_name.as_deref().map(base_type_name)
                            }
                        });
                        let result = match type_name {
                            Some(name) => {
                                let decl = all_decls(&source)
                                    .into_iter()
                                    .find(|d| d.is_top && d.name == name)
                                    .map(|d| (uri.clone(), source.clone(), d))
                                    .or_else(|| {
                                        imported_decl(&source, &uri, &texts, &name).map(|r| {
                                            (
                                                r.uri.clone().unwrap_or_else(|| uri.clone()),
                                                r.target_source.clone().unwrap_or_default(),
                                                DeclInfo {
                                                    name: r.name.clone(),
                                                    kind: r.kind,
                                                    name_span: r.name_span,
                                                    detail: r.detail.clone(),
                                                    container: None,
                                                    params: Vec::new(),
                                                    ty_name: None,
                                                    is_top: true,
                                                    type_params: Vec::new(),
                                                },
                                            )
                                        })
                                    });
                                match decl {
                                    Some((decl_uri, decl_source, d)) => format!(
                                        "{{\"uri\":\"{}\",\"range\":{}}}",
                                        json_escape(&decl_uri),
                                        range_json(
                                            span_pos(&decl_source, d.name_span),
                                            span_end_pos(&decl_source, d.name_span, &d.name)
                                        )
                                    ),
                                    None => "null".to_string(),
                                }
                            }
                            None => "null".to_string(),
                        };
                        send_result(&mut out, &id, &result);
                    }
                    _ => {
                        // implementation: trait -> impl blocks,
                        // trait method -> implementing methods.
                        let mut locations: Vec<String> = Vec::new();
                        if let Some((word, _, _, r)) = &resolved {
                            if let Some(prog) = parse_doc(&source) {
                                for item in &prog.items {
                                    if let Item::Impl(im) = item {
                                        if r.kind == 11
                                            && im.trait_name.as_deref() == Some(word.as_str())
                                        {
                                            if let Some(span) =
                                                name_token_span(&source, word, im.span)
                                            {
                                                locations.push(format!(
                                                    "{{\"uri\":\"{}\",\"range\":{}}}",
                                                    json_escape(&uri),
                                                    range_json(
                                                        span_pos(&source, span),
                                                        span_end_pos(&source, span, word)
                                                    )
                                                ));
                                            }
                                        }
                                        if r.container.is_some()
                                            && im.trait_name.as_deref() == r.container.as_deref()
                                        {
                                            for m in &im.methods {
                                                if &m.name == word {
                                                    if let Some(span) =
                                                        name_token_span(&source, word, m.span)
                                                    {
                                                        locations.push(format!(
                                                            "{{\"uri\":\"{}\",\"range\":{}}}",
                                                            json_escape(&uri),
                                                            range_json(
                                                                span_pos(&source, span),
                                                                span_end_pos(&source, span, word)
                                                            )
                                                        ));
                                                    }
                                                }
                                            }
                                        }
                                    }
                                }
                            }
                        }
                        send_result(&mut out, &id, &format!("[{}]", locations.join(",")));
                    }
                }
            }
            "textDocument/diagnostic" => {
                // Pull diagnostics (LSP 3.17, closure11):
                // full report for the document plus
                // relatedDocuments for imported files with
                // errors, from the same computation as
                // publishDiagnostics.
                let id = id.unwrap_or(Json::Num("1".into()));
                let uri = param_uri(&params);
                let source = docs.get(&uri).map(|d| d.text.clone()).unwrap_or_default();
                let groups = diagnostic_groups(&uri, &source, lint_diagnostics);
                let mut items = String::new();
                let mut related: Vec<String> = Vec::new();
                for (group_uri, diags) in groups {
                    if group_uri == uri {
                        items = diags.join(",");
                    } else if !diags.is_empty() {
                        related.push(format!(
                            "\"{}\":{{\"kind\":\"full\",\"items\":[{}]}}",
                            json_escape(&group_uri),
                            diags.join(",")
                        ));
                    }
                }
                let related_json = if related.is_empty() {
                    String::new()
                } else {
                    format!(",\"relatedDocuments\":{{{}}}", related.join(","))
                };
                send_result(
                    &mut out,
                    &id,
                    &format!("{{\"kind\":\"full\",\"items\":[{items}]{related_json}}}"),
                );
            }
            "textDocument/completion" => {
                let id = id.unwrap_or(Json::Num("1".into()));
                let uri = param_uri(&params);
                let (line, character) = param_position(&params);
                let source = docs.get(&uri).map(|d| d.text.clone()).unwrap_or_default();
                let texts = doc_texts(&docs);
                let items = completion_items(&source, &uri, &texts, line, character);
                send_result(
                    &mut out,
                    &id,
                    &format!("{{\"isIncomplete\":false,\"items\":[{}]}}", items.join(",")),
                );
            }
            "textDocument/signatureHelp" => {
                let id = id.unwrap_or(Json::Num("1".into()));
                let uri = param_uri(&params);
                let (line, character) = param_position(&params);
                let source = docs.get(&uri).map(|d| d.text.clone()).unwrap_or_default();
                let texts = doc_texts(&docs);
                let result = signature_help(&source, &uri, &texts, line, character)
                    .unwrap_or_else(|| "null".to_string());
                send_result(&mut out, &id, &result);
            }
            "textDocument/documentSymbol" => {
                let id = id.unwrap_or(Json::Num("1".into()));
                let uri = param_uri(&params);
                let source = docs.get(&uri).map(|d| d.text.clone()).unwrap_or_default();
                let symbols = document_symbols(&source)
                    .iter()
                    .map(|s| s.to_json())
                    .collect::<Vec<_>>()
                    .join(",");
                send_result(&mut out, &id, &format!("[{symbols}]"));
            }
            "textDocument/references"
            | "textDocument/prepareRename"
            | "textDocument/rename"
            | "textDocument/documentHighlight" => {
                let id = id.unwrap_or(Json::Num("1".into()));
                let uri = param_uri(&params);
                let (line, character) = param_position(&params);
                let source = docs.get(&uri).map(|d| d.text.clone()).unwrap_or_default();
                let texts = doc_texts(&docs);
                let resolved = resolve_at(&source, &uri, &texts, line, character);
                // Occurrence set for the resolved symbol:
                // locals stay in this file; top-level and
                // unique-member symbols cross files (the
                // declaring file plus importers).
                let occurrence_set =
                    |include_declaration: bool| -> Option<Vec<(String, Vec<(Pos, Pos)>)>> {
                        let (_, _, _, r) = resolved.as_ref()?;
                        if r.is_builtin {
                            return None;
                        }
                        if r.is_local {
                            let local = r.local.as_ref()?;
                            Some(vec![(
                                uri.clone(),
                                local_occurrences(&source, local, include_declaration),
                            )])
                        } else {
                            // Top-level, or a member: unique
                            // members match by name as before;
                            // a member name shared by several
                            // types matches only occurrences
                            // attributed to its owning type
                            // (batch 13), never the other
                            // type's member.
                            let target_uri = r.uri.clone().unwrap_or_else(|| uri.clone());
                            let target_source =
                                r.target_source.clone().unwrap_or_else(|| source.clone());
                            let member_unique = !r.is_top && unique_member(&target_source, &r.name);
                            Some(cross_file_occurrences(
                                &target_uri,
                                &target_source,
                                &r.name,
                                r.name_span,
                                include_declaration,
                                !r.is_top,
                                r.container.as_deref(),
                                member_unique,
                                &texts,
                                &roots,
                            ))
                        }
                    };
                match method.as_str() {
                    "textDocument/references" => {
                        let include_declaration = params
                            .get("context")
                            .and_then(|c| c.get("includeDeclaration"))
                            != Some(&Json::Bool(false));
                        let locations = occurrence_set(include_declaration)
                            .unwrap_or_default()
                            .iter()
                            .flat_map(|(file_uri, occs)| {
                                occs.iter().map(move |(s, e)| {
                                    format!(
                                        "{{\"uri\":\"{}\",\"range\":{}}}",
                                        json_escape(file_uri),
                                        range_json(*s, *e)
                                    )
                                })
                            })
                            .collect::<Vec<_>>()
                            .join(",");
                        send_result(&mut out, &id, &format!("[{locations}]"));
                    }
                    "textDocument/documentHighlight" => {
                        let toks = tokens_of(&source);
                        let current_occs: Vec<(Pos, Pos)> = occurrence_set(true)
                            .unwrap_or_default()
                            .into_iter()
                            .filter(|(u, _)| u == &uri)
                            .flat_map(|(_, occs)| occs)
                            .collect();
                        let highlights = current_occs
                            .iter()
                            .map(|(s, e)| {
                                // Write when followed by an
                                // assignment operator or when the
                                // occurrence is the declaration.
                                let is_decl = resolved.as_ref().is_some_and(|(_, _, _, r)| {
                                    span_pos(&source, r.name_span) == *s
                                });
                                let write = is_decl
                                    || toks.iter().any(|t| {
                                        span_pos(&source, t.span) == *e
                                            && matches!(
                                                t.tok,
                                                Tok::Eq
                                                    | Tok::PlusEq
                                                    | Tok::MinusEq
                                                    | Tok::StarEq
                                                    | Tok::SlashEq
                                                    | Tok::PercentEq
                                            )
                                    });
                                format!(
                                    "{{\"range\":{},\"kind\":{}}}",
                                    range_json(*s, *e),
                                    if write { 3 } else { 2 }
                                )
                            })
                            .collect::<Vec<_>>()
                            .join(",");
                        send_result(&mut out, &id, &format!("[{highlights}]"));
                    }
                    "textDocument/prepareRename" => {
                        let result = match (&resolved, occurrence_set(true)) {
                            (Some((word, start, end, _)), Some(_)) => format!(
                                "{{\"range\":{},\"placeholder\":\"{}\"}}",
                                range_json(*start, *end),
                                json_escape(word)
                            ),
                            _ => "null".to_string(),
                        };
                        send_result(&mut out, &id, &result);
                    }
                    _ => {
                        // textDocument/rename
                        let new_name = params
                            .get("newName")
                            .and_then(|n| n.as_str())
                            .unwrap_or_default()
                            .to_string();
                        match (&resolved, occurrence_set(true)) {
                            (Some((word, _, _, r)), Some(per_file)) => {
                                let target_source = r
                                    .target_source
                                    .clone()
                                    .unwrap_or_else(|| source.clone());
                                let validation = if r.is_local {
                                    valid_local_name(&new_name, &source, r)
                                } else if r.is_top {
                                    valid_new_name(&new_name, &target_source, word)
                                } else {
                                    valid_member_name(&new_name, &target_source, r)
                                };
                                match validation {
                                    Ok(()) => {
                                        let changes = per_file
                                            .iter()
                                            .map(|(file_uri, occs)| {
                                                let edits = occs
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
                                                format!(
                                                    "\"{}\":[{edits}]",
                                                    json_escape(file_uri)
                                                )
                                            })
                                            .collect::<Vec<_>>()
                                            .join(",");
                                        send_result(
                                            &mut out,
                                            &id,
                                            &format!("{{\"changes\":{{{changes}}}}}"),
                                        );
                                    }
                                    Err(message) => {
                                        send_error(&mut out, &id, -32602, &message)
                                    }
                                }
                            }
                            (Some((_, _, _, r)), None) if !r.is_top && !r.is_local => {
                                send_error(
                                    &mut out,
                                    &id,
                                    -32602,
                                    "this member could not be attributed to an owning type, so renaming it here could touch the wrong type",
                                )
                            }
                            _ => send_error(
                                &mut out,
                                &id,
                                -32602,
                                "rename is supported for top-level declarations, locals and members",
                            ),
                        }
                    }
                }
            }
            "textDocument/formatting" => {
                let id = id.unwrap_or(Json::Num("1".into()));
                let uri = param_uri(&params);
                let source = docs.get(&uri).map(|d| d.text.clone()).unwrap_or_default();
                let options = format_options(&params);
                match parse_doc_fmt(&source, &uri) {
                    None => send_error(
                        &mut out,
                        &id,
                        -32602,
                        "cannot format: the document does not parse",
                    ),
                    Some(prog) => {
                        let formatted = formatted_document(&source, &prog, &options);
                        let formatted = with_doc_newline(&formatted, &source);
                        let result = if formatted == source {
                            "[]".to_string()
                        } else {
                            format!(
                                "[{{\"range\":{},\"newText\":\"{}\"}}]",
                                range_json((0, 0), doc_end_pos(&source)),
                                json_escape(&formatted)
                            )
                        };
                        send_result(&mut out, &id, &result);
                    }
                }
            }
            "textDocument/rangeFormatting" => {
                let id = id.unwrap_or(Json::Num("1".into()));
                let uri = param_uri(&params);
                let source = docs.get(&uri).map(|d| d.text.clone()).unwrap_or_default();
                let options = format_options(&params);
                let range = params.get("range");
                let start_line = range
                    .and_then(|r| r.get("start"))
                    .and_then(|p| p.get("line"))
                    .and_then(|v| v.as_usize())
                    .unwrap_or(0);
                let end_line = range
                    .and_then(|r| r.get("end"))
                    .and_then(|p| p.get("line"))
                    .and_then(|v| v.as_usize())
                    .unwrap_or(start_line);
                let end_char = range
                    .and_then(|r| r.get("end"))
                    .and_then(|p| p.get("character"))
                    .and_then(|v| v.as_usize())
                    .unwrap_or(0);
                // Closure22: a selection ending at column 0
                // of a line does not include that line; a
                // reversed range is normalized.
                let (start_line, end_line) = if end_line < start_line {
                    (end_line, start_line)
                } else if end_char == 0 && end_line > start_line {
                    (start_line, end_line - 1)
                } else {
                    (start_line, end_line)
                };
                match parse_doc_fmt(&source, &uri) {
                    None => send_error(
                        &mut out,
                        &id,
                        -32602,
                        "cannot format: the document does not parse",
                    ),
                    Some(prog) => {
                        let formatted = formatted_document(&source, &prog, &options);
                        let mut edits =
                            range_format_edits(&source, &formatted, start_line, end_line);
                        // A final-newline-only difference is
                        // invisible to the line diff; edit it
                        // when the selection reaches EOF
                        // (closure23 stage 9).
                        let source_final = source.chars().rev().take_while(|c| *c == '\n').count();
                        let formatted_final =
                            formatted.chars().rev().take_while(|c| *c == '\n').count();
                        let last_line = source.lines().count().saturating_sub(1);
                        if source_final != formatted_final && end_line >= last_line {
                            if formatted_final > source_final {
                                let at = doc_end_pos(&source);
                                if !edits.iter().any(|(s, e, _)| *s <= at && at <= *e) {
                                    edits.push((
                                        at,
                                        at,
                                        "\n".repeat(formatted_final - source_final),
                                    ));
                                }
                            } else {
                                let end = doc_end_pos(&source);
                                let start = (end.0 - (source_final - formatted_final), 0);
                                // The line diff may already
                                // delete those blank lines;
                                // never delete them twice.
                                if !edits.iter().any(|(s, e, _)| *s < end && start < *e) {
                                    edits.push((start, end, String::new()));
                                }
                            }
                        }
                        let result = edits
                            .iter()
                            .map(|(s, e, text)| {
                                format!(
                                    "{{\"range\":{},\"newText\":\"{}\"}}",
                                    range_json(*s, *e),
                                    json_escape(&with_doc_newline(text, &source))
                                )
                            })
                            .collect::<Vec<_>>()
                            .join(",");
                        send_result(&mut out, &id, &format!("[{result}]"));
                    }
                }
            }
            "textDocument/selectionRange" => {
                let id = id.unwrap_or(Json::Num("1".into()));
                let uri = param_uri(&params);
                let source = docs.get(&uri).map(|d| d.text.clone()).unwrap_or_default();
                let mut results: Vec<String> = Vec::new();
                if let Some(Json::Arr(positions)) = params.get("positions") {
                    for position in positions {
                        let line = position.get("line").and_then(|v| v.as_usize()).unwrap_or(0);
                        let character = position
                            .get("character")
                            .and_then(|v| v.as_usize())
                            .unwrap_or(0);
                        results.push(selection_range_json(&source, line, character));
                    }
                }
                send_result(&mut out, &id, &format!("[{}]", results.join(",")));
            }
            "textDocument/semanticTokens/full" | "textDocument/semanticTokens/range" => {
                let id = id.unwrap_or(Json::Num("1".into()));
                let uri = param_uri(&params);
                let source = docs.get(&uri).map(|d| d.text.clone()).unwrap_or_default();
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
                send_result(&mut out, &id, &format!("{{\"data\":[{data}]}}"));
            }
            "textDocument/foldingRange" => {
                let id = id.unwrap_or(Json::Num("1".into()));
                let uri = param_uri(&params);
                let source = docs.get(&uri).map(|d| d.text.clone()).unwrap_or_default();
                send_result(
                    &mut out,
                    &id,
                    &format!("[{}]", folding_ranges(&source).join(",")),
                );
            }
            "textDocument/documentLink" => {
                let id = id.unwrap_or(Json::Num("1".into()));
                let uri = param_uri(&params);
                let source = docs.get(&uri).map(|d| d.text.clone()).unwrap_or_default();
                let texts = doc_texts(&docs);
                send_result(
                    &mut out,
                    &id,
                    &format!("[{}]", document_links(&source, &uri, &texts).join(",")),
                );
            }
            "textDocument/inlayHint" => {
                let id = id.unwrap_or(Json::Num("1".into()));
                let uri = param_uri(&params);
                let source = docs.get(&uri).map(|d| d.text.clone()).unwrap_or_default();
                let r = params.get("range");
                let range = r.map(|r| {
                    (
                        r.get("start")
                            .and_then(|p| p.get("line"))
                            .and_then(|v| v.as_usize())
                            .unwrap_or(0),
                        r.get("end")
                            .and_then(|p| p.get("line"))
                            .and_then(|v| v.as_usize())
                            .unwrap_or(usize::MAX),
                    )
                });
                let texts = doc_texts(&docs);
                send_result(
                    &mut out,
                    &id,
                    &format!("[{}]", inlay_hints(&source, &uri, &texts, range).join(",")),
                );
            }
            "textDocument/codeAction" => {
                let id = id.unwrap_or(Json::Num("1".into()));
                let uri = param_uri(&params);
                let source = docs.get(&uri).map(|d| d.text.clone()).unwrap_or_default();
                let context = params.get("context");
                let diags: Vec<Json> = match context.and_then(|c| c.get("diagnostics")) {
                    Some(Json::Arr(items)) => items.clone(),
                    _ => Vec::new(),
                };
                let only: Option<Vec<Json>> = match context.and_then(|c| c.get("only")) {
                    Some(Json::Arr(items)) => Some(items.clone()),
                    _ => None,
                };
                let actions = code_actions(&source, &uri, &diags, only.as_deref());
                send_result(&mut out, &id, &format!("[{}]", actions.join(",")));
            }

            "textDocument/prepareCallHierarchy" | "textDocument/prepareTypeHierarchy" => {
                let id = id.unwrap_or(Json::Num("1".into()));
                let uri = param_uri(&params);
                let source = docs.get(&uri).map(|d| d.text.clone()).unwrap_or_default();
                let (line, character) = param_position(&params);
                let texts = doc_texts(&docs);
                let result = if method == "textDocument/prepareCallHierarchy" {
                    prepare_call_hierarchy(&source, &uri, line, character, &texts)
                } else {
                    prepare_type_hierarchy(&source, &uri, line, character, &texts)
                };
                send_result(&mut out, &id, &result);
            }
            "callHierarchy/incomingCalls"
            | "callHierarchy/outgoingCalls"
            | "typeHierarchy/supertypes"
            | "typeHierarchy/subtypes" => {
                let id = id.unwrap_or(Json::Num("1".into()));
                let item = params.get("item");
                let uri = item
                    .and_then(|i| i.get("uri"))
                    .and_then(|u| u.as_str())
                    .unwrap_or_default()
                    .to_string();
                let name = item
                    .and_then(|i| i.get("data"))
                    .and_then(|d| d.get("name"))
                    .and_then(|n| n.as_str())
                    .or_else(|| item.and_then(|i| i.get("name")).and_then(|n| n.as_str()))
                    .unwrap_or_default()
                    .to_string();
                let container = item
                    .and_then(|i| i.get("data"))
                    .and_then(|d| d.get("container"))
                    .and_then(|c| c.as_str())
                    .map(|c| c.to_string());
                // The item may name a file that is not open
                // (an imported declaration): read it from
                // disk so hierarchy still resolves.
                let source = docs
                    .get(&uri)
                    .map(|d| d.text.clone())
                    .or_else(|| std::fs::read_to_string(uri_to_path(&uri)).ok())
                    .unwrap_or_default();
                let texts = doc_texts(&docs);
                let result = match method.as_str() {
                    "callHierarchy/incomingCalls" => call_hierarchy_calls(
                        &source,
                        &uri,
                        &name,
                        container.as_deref(),
                        true,
                        &texts,
                        &roots,
                    ),
                    "callHierarchy/outgoingCalls" => call_hierarchy_calls(
                        &source,
                        &uri,
                        &name,
                        container.as_deref(),
                        false,
                        &texts,
                        &roots,
                    ),
                    "typeHierarchy/supertypes" => {
                        type_hierarchy_related(&source, &uri, &name, true, &texts, &roots)
                    }
                    _ => type_hierarchy_related(&source, &uri, &name, false, &texts, &roots),
                };
                send_result(&mut out, &id, &result);
            }
            "textDocument/codeLens" => {
                let id = id.unwrap_or(Json::Num("1".into()));
                let uri = param_uri(&params);
                let source = docs.get(&uri).map(|d| d.text.clone()).unwrap_or_default();
                let texts = doc_texts(&docs);
                send_result(&mut out, &id, &code_lenses(&source, &uri, &texts));
            }
            "textDocument/onTypeFormatting" => {
                let id = id.unwrap_or(Json::Num("1".into()));
                let uri = param_uri(&params);
                let source = docs.get(&uri).map(|d| d.text.clone()).unwrap_or_default();
                let ch = params
                    .get("ch")
                    .and_then(|c| c.as_str())
                    .unwrap_or_default();
                // Only structural triggers reformat; other
                // characters are a no-op edit list. Parseable
                // code reformats locally around the trigger;
                // unparseable mid-typing code (an unclosed
                // block) still gets its indent fixed, never
                // an error the editor surfaces while typing.
                let mut result = "[]".to_string();
                if matches!(ch, "\n" | "}" | ";" | "{") {
                    let options = format_options(&params);
                    let (tab_size, insert_spaces) = (options.tab_size, options.insert_spaces);
                    if let Some(prog) = parse_doc_fmt(&source, &uri) {
                        let formatted = formatted_document(&source, &prog, &options);
                        // On-type formatting is local: only
                        // edit hunks around the trigger line
                        // are returned, never a whole-document
                        // replacement that fights the cursor.
                        let (line, _) = param_position(&params);
                        let edits = range_format_edits(
                            &source,
                            &formatted,
                            line.saturating_sub(2),
                            line + 2,
                        );
                        if !edits.is_empty() {
                            let items: Vec<String> = edits
                                .iter()
                                .map(|(start, end, text)| {
                                    format!(
                                        "{{\"range\":{},\"newText\":\"{}\"}}",
                                        range_json(*start, *end),
                                        json_escape(&with_doc_newline(text, &source))
                                    )
                                })
                                .collect();
                            result = format!("[{}]", items.join(","));
                        }
                    } else {
                        let (line, character) = param_position(&params);
                        result = on_type_indent_edits(
                            &source,
                            line,
                            character,
                            ch,
                            tab_size,
                            insert_spaces,
                        );
                    }
                }
                send_result(&mut out, &id, &result);
            }
            "workspace/symbol" => {
                let id = id.unwrap_or(Json::Num("1".into()));
                let query = params
                    .get("query")
                    .and_then(|q| q.as_str())
                    .unwrap_or_default()
                    .to_lowercase();
                // Open buffers win over disk copies of the
                // same file; the rest of the workspace is
                // scanned from disk.
                let mut files: Vec<(String, String)> = Vec::new();
                let open_paths: Vec<String> = docs.keys().map(|uri| uri_to_path(uri)).collect();
                for (uri, text) in scan_workspace(&roots) {
                    if !open_paths.contains(&uri_to_path(&uri)) {
                        files.push((uri, text));
                    }
                }
                let mut uris: Vec<&String> = docs.keys().collect();
                uris.sort();
                for uri in uris {
                    files.push((uri.clone(), docs[uri].text.clone()));
                }
                let mut found: Vec<String> = Vec::new();
                for (uri, source) in &files {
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
                send_result(&mut out, &id, &format!("[{}]", found.join(",")));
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

/// Re-indent formatter output (4-space levels) to the editor's
/// tabSize / insertSpaces preference.
fn reindent(formatted: &str, tab_size: usize, insert_spaces: bool) -> String {
    if tab_size == 4 && insert_spaces {
        return formatted.to_string();
    }
    let mut out = String::with_capacity(formatted.len());
    for line in formatted.split_inclusive('\n') {
        let (text, newline) = match line.strip_suffix('\n') {
            Some(t) => (t, "\n"),
            None => (line, ""),
        };
        let indent = text.len() - text.trim_start_matches(' ').len();
        let levels = indent / 4;
        let rest = &text[levels * 4..];
        if insert_spaces {
            out.push_str(&" ".repeat(levels * tab_size));
        } else {
            out.push_str(&"\t".repeat(levels));
        }
        out.push_str(rest);
        out.push_str(newline);
    }
    out
}

/// LSP `FormattingOptions` (closure23 stage 9: the
/// trim/final-newline options used to be ignored).
struct FormatOptions {
    tab_size: usize,
    insert_spaces: bool,
    trim_trailing_whitespace: Option<bool>,
    insert_final_newline: Option<bool>,
    trim_final_newlines: Option<bool>,
}

fn format_options(params: &Json) -> FormatOptions {
    let options = params.get("options");
    let get_bool = |key: &str| options.and_then(|o| o.get(key)).and_then(|v| v.as_bool());
    FormatOptions {
        tab_size: options
            .and_then(|o| o.get("tabSize"))
            .and_then(|v| v.as_usize())
            .unwrap_or(4)
            .clamp(1, 16),
        insert_spaces: get_bool("insertSpaces").unwrap_or(true),
        trim_trailing_whitespace: get_bool("trimTrailingWhitespace"),
        insert_final_newline: get_bool("insertFinalNewline"),
        trim_final_newlines: get_bool("trimFinalNewlines"),
    }
}

/// Format a document under the client's options, in
/// internal LF form; callers convert to the document's
/// own newline convention for the edit text.
fn formatted_document(source: &str, prog: &Program, options: &FormatOptions) -> String {
    let formatted = crate::fmt::format_program_with_source(prog, source);
    let formatted = reindent(&formatted, options.tab_size, options.insert_spaces);
    apply_format_options(formatted, source, options)
}

fn apply_format_options(mut formatted: String, source: &str, options: &FormatOptions) -> String {
    if options.trim_trailing_whitespace == Some(true) {
        formatted = formatted
            .split_inclusive('\n')
            .map(|line| match line.strip_suffix('\n') {
                Some(text) => format!("{}\n", text.trim_end()),
                None => line.trim_end().to_string(),
            })
            .collect();
    }
    let source_final = source.chars().rev().take_while(|c| *c == '\n').count();
    if options.trim_final_newlines == Some(false) && source_final > 1 {
        // Preserve the source's extra final newlines.
        while formatted.ends_with('\n') {
            formatted.pop();
        }
        for _ in 0..source_final {
            formatted.push('\n');
        }
    } else if options.insert_final_newline == Some(false) && !source.ends_with('\n') {
        // Do not insert a final newline the source lacks.
        if formatted.ends_with('\n') {
            formatted.pop();
        }
    } else if options.trim_final_newlines == Some(true) {
        while formatted.ends_with("\n\n") {
            formatted.pop();
        }
        if options.insert_final_newline == Some(true) && !formatted.ends_with('\n') {
            formatted.push('\n');
        }
    } else if options.insert_final_newline == Some(true) && !formatted.ends_with('\n') {
        formatted.push('\n');
    }
    formatted
}

/// The document's newline convention: a CRLF document
/// keeps CRLF in formatting edits (closure23 stage 9;
/// document formatting used to rewrite it to LF and
/// range insertions mixed the two).
fn doc_newline(source: &str) -> &'static str {
    if source.contains("\r\n") {
        "\r\n"
    } else {
        "\n"
    }
}

fn with_doc_newline(text: &str, source: &str) -> String {
    if doc_newline(source) == "\r\n" {
        text.replace('\n', "\r\n")
    } else {
        text.to_string()
    }
}

fn valid_local_name(new_name: &str, source: &str, resolved: &Resolved) -> Result<(), String> {
    valid_identifier(new_name)?;
    if new_name == resolved.name {
        return Ok(());
    }
    let Some(local) = &resolved.local else {
        return Ok(());
    };
    // Another binding with the new name whose scope overlaps
    // this one would capture or be captured by the rename.
    let conflict = collect_locals(source).iter().any(|other| {
        other.name == new_name
            && other.name_span != local.name_span
            && span_le(other.scope_start, local.scope_end)
            && span_le(local.scope_start, other.scope_end)
    });
    if conflict {
        return Err(format!(
            "`{new_name}` is already bound in an overlapping scope"
        ));
    }
    Ok(())
}

fn valid_member_name(new_name: &str, source: &str, resolved: &Resolved) -> Result<(), String> {
    valid_identifier(new_name)?;
    if new_name == resolved.name {
        return Ok(());
    }
    let conflict = all_decls(source)
        .iter()
        .any(|d| !d.is_top && d.name == new_name && d.container == resolved.container);
    if conflict {
        return Err(format!(
            "`{new_name}` already exists on {}",
            resolved.container.as_deref().unwrap_or("this type")
        ));
    }
    Ok(())
}

fn valid_identifier(name: &str) -> Result<(), String> {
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
    Ok(())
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

/// Source-preserving parse for formatting: metaprogramming
/// forms stay as written.
fn parse_doc_fmt(source: &str, uri: &str) -> Option<Program> {
    let toks = crate::lexer::lex(source).ok()?;
    // Closure24: seed imported macros/reflection
    // types from the document's imports on disk,
    // exactly as `yevc fmt` does.
    let path = uri_to_path(uri);
    let (seeded_macros, seed, unresolved) =
        crate::fmt_import_seeds(std::path::Path::new(&path), &toks);
    let mut parser = crate::parser::Parser::new(toks).for_formatting();
    parser.seed_macros(seeded_macros);
    parser.seed_contracts(&seed);
    if unresolved {
        parser.tolerate_unknown_meta();
    }
    parser.parse_program().ok()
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
                // A closing brace before the declaration's
                // opening brace (span at a preceding item's
                // end) is not ours to match.
                Tok::RBrace if depth > 0 => {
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
            Item::Import(_, _, _, _) => {}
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
            Item::Macro(m) => {
                out.push(leaf_symbol(
                    source,
                    &m.name,
                    detail_line(source, m.span),
                    12,
                    m.span,
                    false,
                ));
            }
            Item::Actor(a) => {
                let mut sym = leaf_symbol(
                    source,
                    &a.name,
                    detail_line(source, a.span),
                    5,
                    a.span,
                    true,
                );
                for (name, t, span) in &a.fields {
                    sym.children.push(leaf_symbol(
                        source,
                        name,
                        crate::fmt::ty(t),
                        8,
                        *span,
                        false,
                    ));
                }
                for method in &a.methods {
                    if !method.name.starts_with('$') {
                        sym.children.push(method_symbol(source, method));
                    }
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
            Item::Macro(m) => (&m.name, 12, m.span),
            Item::Actor(a) => (&a.name, 5, a.span),
            Item::Import(_, _, _, _) | Item::Impl(_) => continue,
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

/// Word at an LSP position plus its range. The cursor must be
/// on the word or immediately after its last character; a
/// position inside a surrogate pair, in whitespace, or past
/// the end of the line resolves to nothing.
fn word_range_at(source: &str, line: usize, character_utf16: usize) -> Option<(String, Pos, Pos)> {
    let text = source.lines().nth(line)?;
    let chars: Vec<char> = text.chars().collect();
    if chars.is_empty() {
        return None;
    }
    // Char index for the UTF-16 offset, refusing offsets that
    // split a surrogate pair or run past the line.
    let mut units = 0usize;
    let mut idx = chars.len();
    for (i, c) in chars.iter().enumerate() {
        if units == character_utf16 {
            idx = i;
            break;
        }
        if units < character_utf16 && character_utf16 < units + c.len_utf16() {
            return None;
        }
        units += c.len_utf16();
    }
    if idx == chars.len() && units != character_utf16 {
        return None;
    }
    let is_word = |c: char| c.is_alphanumeric() || c == '_';
    let mut at = idx;
    if at >= chars.len() || !is_word(chars[at]) {
        if at > 0 && is_word(chars[at - 1]) {
            at -= 1;
        } else {
            return None;
        }
    }
    let mut start = at;
    while start > 0 && is_word(chars[start - 1]) {
        start -= 1;
    }
    let mut end = at;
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
/// of the same name, member/variant declaration names, and every
/// occurrence shadowed by a local binding of the same name
/// (parameter, `let`/`var`, loop, pattern or closure binding) —
/// renaming the top-level name must not touch the local's uses.
/// Strings and comments never produce tokens, so they never match.
/// Occurrences of a top-level or member symbol
/// across files: the declaring file, plus every open or
/// workspace file that imports it. Files declaring their
/// own top-level symbol of the same name are skipped.
#[allow(clippy::too_many_arguments)]
fn cross_file_occurrences(
    target_uri: &str,
    target_source: &str,
    name: &str,
    decl_name_span: Span,
    include_declaration: bool,
    is_member: bool,
    member_container: Option<&str>,
    member_unique: bool,
    docs: &std::collections::HashMap<String, String>,
    roots: &[String],
) -> Vec<(String, Vec<(Pos, Pos)>)> {
    let mut files: Vec<(String, String)> = Vec::new();
    let open_paths: Vec<String> = docs.keys().map(|uri| uri_to_path(uri)).collect();
    for (uri, text) in scan_workspace(roots) {
        if !open_paths.contains(&uri_to_path(&uri)) {
            files.push((uri, text));
        }
    }
    let mut uris: Vec<&String> = docs.keys().collect();
    uris.sort();
    for uri in uris {
        files.push((uri.clone(), docs[uri].clone()));
    }
    if !files.iter().any(|(u, _)| u == target_uri) {
        files.push((target_uri.to_string(), target_source.to_string()));
    }
    let target_path = uri_to_path(target_uri);
    let mut out = Vec::new();
    for (file_uri, text) in &files {
        let is_target = uri_to_path(file_uri) == target_path;
        if !is_target {
            if !is_member && all_decls(text).iter().any(|d| d.is_top && d.name == name) {
                continue;
            }
            let imports_target = imports_of(text).iter().any(|(written, _)| {
                read_import(file_uri, docs, written)
                    .map(|(u, _)| uri_to_path(&u) == target_path)
                    .unwrap_or(false)
            });
            if !imports_target {
                continue;
            }
        }
        let decl_span = if is_target {
            decl_name_span
        } else {
            Span::default()
        };
        let occs = if is_member && !member_unique {
            // Same-named member of another type exists:
            // only occurrences attributed to the owning
            // type count. An importer that declares its
            // own type with the container's name shadows
            // the import, so it is skipped entirely.
            if !is_target
                && member_container.is_some_and(|container| {
                    all_decls(text)
                        .iter()
                        .any(|d| d.is_top && d.name == container)
                })
            {
                Vec::new()
            } else {
                // Cross-file inference (batch 14): a
                // receiver bound from an imported
                // function attributes in the importer.
                let inference = decls_with_imports(text, file_uri, docs);
                attributed_member_occurrences_ex_in(
                    text,
                    name,
                    member_container,
                    if is_target {
                        Some(decl_name_span)
                    } else {
                        None
                    },
                    false,
                    include_declaration,
                    &inference,
                )
            }
        } else if is_member {
            member_occurrences(text, name, decl_span, include_declaration)
        } else {
            occurrences(text, name, decl_span, include_declaration)
        };
        if !occs.is_empty() {
            out.push((file_uri.clone(), occs));
        }
    }
    out
}

fn occurrences(
    source: &str,
    name: &str,
    decl_name_span: Span,
    include_declaration: bool,
) -> Vec<(Pos, Pos)> {
    let toks = tokens_of(source);
    let locals = collect_locals(source);
    let member_decl_spans: Vec<Span> = all_decls(source)
        .iter()
        .filter(|d| !d.is_top)
        .map(|d| d.name_span)
        .collect();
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
        // Shadowed by a local binding of the same name?
        if locals.iter().any(|l| {
            l.name == name
                && (l.name_span == t.span
                    || (span_le(l.scope_start, t.span) && span_le(t.span, l.scope_end)))
        }) {
            continue;
        }
        if member_decl_spans.contains(&t.span) {
            continue;
        }
        let prev = if i > 0 { Some(&toks[i - 1].tok) } else { None };
        let next = toks.get(i + 1).map(|t| &t.tok);
        match prev {
            Some(Tok::Dot) | Some(Tok::ColonColon) => continue,
            Some(Tok::Let) | Some(Tok::Var) | Some(Tok::For) => continue,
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

/// Occurrences of one local binding: its declaration plus uses
/// inside its scope, excluding member accesses, field positions
/// and uses captured by a nested shadowing binding.
fn local_occurrences(
    source: &str,
    local: &LocalInfo,
    include_declaration: bool,
) -> Vec<(Pos, Pos)> {
    let toks = tokens_of(source);
    let locals = collect_locals(source);
    let mut out = Vec::new();
    for (i, t) in toks.iter().enumerate() {
        if !matches!(&t.tok, Tok::Ident(n) if n == &local.name) {
            continue;
        }
        if t.span == local.name_span {
            if include_declaration {
                out.push((
                    span_pos(source, t.span),
                    span_end_pos(source, t.span, &local.name),
                ));
            }
            continue;
        }
        if !(span_le(local.scope_start, t.span) && span_le(t.span, local.scope_end)) {
            continue;
        }
        // Captured by a nested binding of the same name?
        let shadowed = locals.iter().any(|other| {
            other.name == local.name
                && other.name_span != local.name_span
                && span_le(local.scope_start, other.scope_start)
                && (other.name_span == t.span
                    || (span_le(other.scope_start, t.span)
                        && span_le(t.span, other.scope_end)
                        && (other.scope_start.line, other.scope_start.col)
                            > (local.scope_start.line, local.scope_start.col)))
        });
        if shadowed {
            continue;
        }
        let prev = if i > 0 { Some(&toks[i - 1].tok) } else { None };
        let next = toks.get(i + 1).map(|t| &t.tok);
        if matches!(prev, Some(Tok::Dot) | Some(Tok::ColonColon)) {
            continue;
        }
        if next == Some(&Tok::Colon) {
            continue;
        }
        out.push((
            span_pos(source, t.span),
            span_end_pos(source, t.span, &local.name),
        ));
    }
    out
}

/// Occurrences of a member (field/method/variant/property):
/// its declaration, `.name` and `Type::name` accesses, and
/// `name:` field positions. Only used when the member name is
/// unique in the file, so no other type's member can match.
fn member_occurrences(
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
        let is_member_use =
            matches!(prev, Some(Tok::Dot) | Some(Tok::ColonColon)) || next == Some(&Tok::Colon);
        if is_member_use {
            out.push((span_pos(source, t.span), span_end_pos(source, t.span, name)));
        }
    }
    out
}

/// Occurrences of a member attributed by receiver type
/// (closure batch 11): `.name` counts only when the
/// receiver's inferred type resolves to this declaration
/// (including through a subclass), `Type::name` only for
/// the owning type, and a `name:` field position only
/// inside a struct literal / pattern of the owning type.
/// When the member name is unique in the file, an
/// unknown-receiver `.name` also counts (the old rule);
/// otherwise unknown receivers are not guessed.
fn attributed_member_occurrences(
    source: &str,
    decl: &DeclInfo,
    decls: &[DeclInfo],
    locals: &[LocalInfo],
    include_declaration: bool,
) -> Vec<(Pos, Pos)> {
    let unique = decls
        .iter()
        .filter(|d| !d.is_top && d.name == decl.name)
        .count()
        == 1;
    let _ = locals;
    attributed_member_occurrences_ex_in(
        source,
        &decl.name,
        decl.container.as_deref(),
        Some(decl.name_span),
        unique,
        include_declaration,
        decls,
    )
}

/// Attributed member occurrences by name + owning type,
/// for files that may not declare the member (importers,
/// batch 13). `decl_span` is set only in the declaring
/// file. `unique_fallback` lets an unknown-receiver
/// `.name` count, and is only true when the name is
/// unique in the declaring file (code-lens counts);
/// references/rename for a shared name pass false, so
/// unknown receivers are never guessed.
#[cfg(test)]
fn attributed_member_occurrences_ex(
    source: &str,
    name: &str,
    container: Option<&str>,
    decl_span: Option<Span>,
    unique_fallback: bool,
    include_declaration: bool,
) -> Vec<(Pos, Pos)> {
    attributed_member_occurrences_ex_in(
        source,
        name,
        container,
        decl_span,
        unique_fallback,
        include_declaration,
        &all_decls(source),
    )
}

/// As above, with receiver types inferred against
/// `inference` declarations (batch 14: imported
/// declarations included, so a receiver bound from an
/// imported function attributes correctly in an
/// importer).
#[allow(clippy::too_many_arguments)]
fn attributed_member_occurrences_ex_in(
    source: &str,
    name: &str,
    container: Option<&str>,
    decl_span: Option<Span>,
    unique_fallback: bool,
    include_declaration: bool,
    inference: &[DeclInfo],
) -> Vec<(Pos, Pos)> {
    let toks = tokens_of(source);
    let decls = inference.to_vec();
    let locals = collect_locals_with(source, &decls);
    let unique = unique_fallback;
    let mut out = Vec::new();
    for (i, t) in toks.iter().enumerate() {
        if !matches!(&t.tok, Tok::Ident(n) if n == name) {
            continue;
        }
        if Some(t.span) == decl_span {
            if include_declaration {
                out.push((span_pos(source, t.span), span_end_pos(source, t.span, name)));
            }
            continue;
        }
        let prev = if i > 0 { Some(&toks[i - 1].tok) } else { None };
        let next = toks.get(i + 1).map(|t| &t.tok);
        let attributed = match prev {
            Some(Tok::Dot) => {
                match receiver_type_full(source, &toks, i - 1, t.span, &decls, &locals) {
                    Some(full_ty) => {
                        let base = base_type_name(&full_ty);
                        // Receiver is the owning type itself
                        // (the importer case, where the
                        // member is not declared locally),
                        // or resolves through inheritance
                        // to this declaration / container.
                        Some(base.as_str()) == container
                            || member_decl_in(source, &decls, &base, name).is_some_and(|found| {
                                // Container must match too:
                                // with imported declarations in
                                // `decls` (batch 14), a span
                                // alone could coincide with a
                                // same-named member of another
                                // type in another file.
                                found.container.as_deref() == container
                                    && (decl_span.is_none() || Some(found.name_span) == decl_span)
                            })
                    }
                    None => unique,
                }
            }
            Some(Tok::ColonColon) => {
                i >= 2
                    && matches!(&toks[i - 2].tok, Tok::Ident(owner)
                        if Some(owner.as_str()) == container)
            }
            _ if next == Some(&Tok::Colon) => {
                // Field position: find the enclosing `{`
                // and the type name written before it.
                let mut depth = 0i32;
                let mut owner = None;
                let mut j = i;
                while j > 0 {
                    j -= 1;
                    match toks[j].tok {
                        Tok::RBrace => depth += 1,
                        Tok::LBrace => {
                            if depth == 0 {
                                if j > 0 {
                                    if let Tok::Ident(name) = &toks[j - 1].tok {
                                        owner = Some(name.clone());
                                    }
                                }
                                break;
                            }
                            depth -= 1;
                        }
                        _ => {}
                    }
                }
                owner.as_deref() == container || unique && owner.is_none()
            }
            _ => false,
        };
        if attributed {
            out.push((span_pos(source, t.span), span_end_pos(source, t.span, name)));
        }
    }
    out
}

/// True when `name` names exactly one member in the file, so
/// member references/rename cannot touch another type.
fn unique_member(source: &str, name: &str) -> bool {
    all_decls(source)
        .iter()
        .filter(|d| !d.is_top && d.name == name)
        .count()
        == 1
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
/// 5 enumMember, 6 string, 7 number, 8 comment, 9 parameter;
/// modifiers 1=declaration, 2=readonly.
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
    let locals = collect_locals(source);
    let member_decl_spans: Vec<Span> = all_decls(source)
        .iter()
        .filter(|d| !d.is_top)
        .map(|d| d.name_span)
        .collect();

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
                let is_decl = decl_spans.contains(&t.span)
                    || member_decl_spans.contains(&t.span)
                    || locals.iter().any(|l| l.name_span == t.span);
                let decl_mod = if is_decl { 1 } else { 0 };
                const CONTEXTUAL: &[&str] = &[
                    "pub",
                    "protected",
                    "private",
                    "abstract",
                    "final",
                    "sealed",
                    "override",
                    "extends",
                    "implements",
                    "super",
                    "macro",
                    "module",
                    "unsafe",
                    "throws",
                    "try",
                    "generator",
                    "lazy",
                    "actor",
                    "yield",
                    "requires",
                    "ensures",
                    "invariant",
                    "variant",
                ];
                let is_param = name == "self"
                    || locals.iter().any(|l| {
                        l.name == *name
                            && l.detail.starts_with("parameter")
                            && (l.name_span == t.span
                                || (span_le(l.scope_start, t.span) && span_le(t.span, l.scope_end)))
                    });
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
                } else if CONTEXTUAL.contains(&name.as_str())
                    && next != Some(&Tok::LParen)
                    && prev != Some(&Tok::Dot)
                {
                    (name.clone(), 0, 0)
                } else if is_param {
                    (name.clone(), 9, decl_mod)
                } else if name == "Self" {
                    (name.clone(), 2, 0)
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
    // Comment tokens (the lexer discards comments): scan the
    // source outside strings, one token per line segment.
    {
        let chars: Vec<char> = source.chars().collect();
        let mut i = 0usize;
        let mut line0 = 0usize;
        let mut line_start = 0usize; // char index of line start
        let col16 = |from: usize, to: usize, chars: &[char]| -> usize {
            chars[from..to].iter().map(|c| c.len_utf16()).sum()
        };
        while i < chars.len() {
            let c = chars[i];
            if c == '\n' {
                line0 += 1;
                i += 1;
                line_start = i;
            } else if c == '/' && chars.get(i + 1) == Some(&'/') {
                let start = i;
                while i < chars.len() && chars[i] != '\n' {
                    i += 1;
                }
                if range.is_none_or(|(lo, hi)| line0 >= lo && line0 <= hi) {
                    found.push((
                        line0,
                        col16(line_start, start, &chars),
                        col16(start, i, &chars),
                        8,
                        0,
                    ));
                }
            } else if c == '/' && chars.get(i + 1) == Some(&'*') {
                // Block comment: one token per line segment.
                let mut seg_start = i;
                let mut seg_line = line0;
                let mut seg_line_start = line_start;
                // Closure53-a: block comments nest.
                let mut comment_depth = 1usize;
                i += 2;
                loop {
                    if i >= chars.len() {
                        break;
                    }
                    if chars[i] == '/' && chars.get(i + 1) == Some(&'*') {
                        comment_depth += 1;
                        i += 2;
                        continue;
                    }
                    if chars[i] == '*' && chars.get(i + 1) == Some(&'/') {
                        comment_depth -= 1;
                        i += 2;
                        if comment_depth > 0 {
                            continue;
                        }
                        if range.is_none_or(|(lo, hi)| seg_line >= lo && seg_line <= hi) {
                            found.push((
                                seg_line,
                                col16(seg_line_start, seg_start, &chars),
                                col16(seg_start, i, &chars),
                                8,
                                0,
                            ));
                        }
                        break;
                    }
                    if chars[i] == '\n' {
                        if range.is_none_or(|(lo, hi)| seg_line >= lo && seg_line <= hi)
                            && i > seg_start
                        {
                            found.push((
                                seg_line,
                                col16(seg_line_start, seg_start, &chars),
                                col16(seg_start, i, &chars),
                                8,
                                0,
                            ));
                        }
                        line0 += 1;
                        i += 1;
                        line_start = i;
                        seg_start = i;
                        seg_line = line0;
                        seg_line_start = line_start;
                    } else {
                        i += 1;
                    }
                }
            } else if c == '"' || (c == 'f' && chars.get(i + 1) == Some(&'"')) {
                if c == 'f' {
                    i += 1;
                }
                i += 1;
                while i < chars.len() && chars[i] != '\n' {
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
            } else {
                i += 1;
            }
        }
    }
    found.sort_by_key(|a| (a.0, a.1));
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
    // Raw string r"..." / r#"..."#: no escapes, ends at a
    // quote followed by the same number of '#'.
    if chars.get(i) == Some(&'r') {
        let mut hashes = 0usize;
        while chars.get(i + 1 + hashes) == Some(&'#') {
            hashes += 1;
        }
        if chars.get(i + 1 + hashes) == Some(&'"') {
            for _ in 0..hashes + 2 {
                out.push(chars[i]);
                i += 1;
            }
            while i < chars.len() {
                let c = chars[i];
                out.push(c);
                i += 1;
                if c == '"' && (0..hashes).all(|k| chars.get(i + k) == Some(&'#')) {
                    out.extend(std::iter::repeat_n('#', hashes));
                    break;
                }
            }
            return out;
        }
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

// ---- declaration / local-scope model (wave 8) ----
// One model drives hover, definition, type definition,
// implementation, completion, signature help, references,
// rename, highlight and inlay hints, so they agree with each
// other instead of each scanning lines its own way.

use crate::ast::{
    ArmBody, Block, Expr, ExprKind, InterpSeg, LetChainSeg, Pattern, SelectArmKind, Stmt,
    StmtOrBlock, TypeExpr,
};

#[derive(Clone, Debug)]
struct DeclInfo {
    name: String,
    /// LSP SymbolKind.
    kind: u32,
    name_span: Span,
    detail: String,
    /// Owning type/trait for fields, methods and variants.
    container: Option<String>,
    /// (name, type) pairs for functions/methods/variants.
    params: Vec<(String, String)>,
    /// Base type name: field/const type or function return type.
    ty_name: Option<String>,
    is_top: bool,
    /// Generic type parameter names of this declaration
    /// (closure batch 11): a struct/class/enum/trait/fn
    /// `Box<T>` / `fn id<T>(...)`. Receiver inference
    /// substitutes them from the receiver's type arguments
    /// or a generic call's arguments.
    type_params: Vec<String>,
}

#[derive(Clone, Debug)]
struct LocalInfo {
    name: String,
    name_span: Span,
    detail: String,
    ty_name: Option<String>,
    scope_start: Span,
    scope_end: Span,
}

fn span_le(a: Span, b: Span) -> bool {
    (a.line, a.col) <= (b.line, b.col)
}

/// Full type name (`List<Point>`, `Option<Int>`), references
/// stripped: receiver inference needs the type arguments to
/// type index / for-each / unwrap receivers, not just the
/// base name.
fn type_base_name(ty: &TypeExpr) -> Option<String> {
    match ty {
        TypeExpr::Ref(_, inner, _) => type_base_name(inner),
        TypeExpr::Tuple(_, _) | TypeExpr::Fn(_, _, _) => None,
        _ => Some(crate::fmt::ty(ty)),
    }
}

/// Base name of a full type (`List<Point>` -> `List`).
fn base_type_name(full: &str) -> String {
    let full = full
        .trim()
        .trim_start_matches('&')
        .trim_start_matches("mut ");
    match full.find('<') {
        Some(at) => full[..at].trim().to_string(),
        None => full.to_string(),
    }
}

/// The `index`-th type argument of a full generic type.
fn generic_arg(full: &str, index: usize) -> Option<String> {
    let start = full.find('<')? + 1;
    let end = full.rfind('>')?;
    if end <= start {
        return None;
    }
    let inner = &full[start..end];
    let mut depth = 0i32;
    let mut parts: Vec<String> = Vec::new();
    let mut cur = String::new();
    for ch in inner.chars() {
        match ch {
            '<' | '(' => {
                depth += 1;
                cur.push(ch);
            }
            '>' | ')' => {
                depth -= 1;
                cur.push(ch);
            }
            ',' if depth == 0 => {
                parts.push(cur.trim().to_string());
                cur = String::new();
            }
            _ => cur.push(ch),
        }
    }
    parts.push(cur.trim().to_string());
    parts.get(index).cloned()
}

/// Element type of an indexable / iterable full type.
fn element_type(full: &str) -> Option<String> {
    match base_type_name(full).as_str() {
        "List" | "Array" | "Generator" | "Channel" | "Task" | "Option" => generic_arg(full, 0),
        "Result" => generic_arg(full, 0),
        "String" => Some("Char".into()),
        _ => None,
    }
}

// ---- closure batch 11: generic type substitution ----
// Receiver inference used to stop at a bare type parameter
// (`Box<Point>.value` typed `T`). These helpers substitute
// a container's type parameters from the receiver's type
// arguments, and a generic function's parameters from its
// explicit type arguments or by unifying parameter types
// against the inferred argument types. Anything that does
// not unify stays unknown, never guessed.

/// Replace whole-identifier occurrences of type parameters
/// in a full type (`List<T>` with T=Point -> `List<Point>`).
fn substitute_type(full: &str, map: &[(String, String)]) -> String {
    if map.is_empty() {
        return full.to_string();
    }
    let mut out = String::new();
    let mut ident = String::new();
    let flush = |ident: &mut String, out: &mut String| {
        if !ident.is_empty() {
            match map.iter().find(|(name, _)| name == ident) {
                Some((_, value)) => out.push_str(value),
                None => out.push_str(ident),
            }
            ident.clear();
        }
    };
    for ch in full.chars() {
        if ch.is_alphanumeric() || ch == '_' {
            ident.push(ch);
        } else {
            flush(&mut ident, &mut out);
            out.push(ch);
        }
    }
    flush(&mut ident, &mut out);
    out
}

/// Type-parameter map for a receiver of full type
/// `Box<Point>` against its container declaration.
fn receiver_type_map(decls: &[DeclInfo], receiver_full: &str) -> Vec<(String, String)> {
    let base = base_type_name(receiver_full);
    let Some(container) = decls.iter().find(|d| d.is_top && d.name == base) else {
        return Vec::new();
    };
    let mut map = Vec::new();
    for (index, param) in container.type_params.iter().enumerate() {
        if let Some(arg) = generic_arg(receiver_full, index) {
            map.push((param.clone(), arg));
        }
    }
    map
}

/// A member's type with the receiver's type arguments
/// substituted (`Box<Point>.value: T` -> `Point`).
fn member_type_substituted(
    decls: &[DeclInfo],
    receiver_full: &str,
    member: &DeclInfo,
) -> Option<String> {
    let mut map = receiver_type_map(decls, receiver_full);
    if map.is_empty() {
        // Inherited member: zip the declaring container's
        // parameters with the receiver's type arguments.
        if let Some(container_name) = &member.container {
            if let Some(container) = decls.iter().find(|d| d.is_top && &d.name == container_name) {
                for (index, param) in container.type_params.iter().enumerate() {
                    if let Some(arg) = generic_arg(receiver_full, index) {
                        map.push((param.clone(), arg));
                    }
                }
            }
        }
    }
    member.ty_name.as_ref().map(|ty| substitute_type(ty, &map))
}

/// Unify a parameter type pattern against an actual type,
/// recording type-parameter bindings (`List<T>` against
/// `List<Point>` binds T=Point; `Pair<T, U>` binds both).
/// Conflicting bindings keep the first and fail the match
/// for that parameter, so the caller can stay unknown.
fn unify_type_param(
    pattern: &str,
    actual: &str,
    params: &[String],
    map: &mut Vec<(String, String)>,
) {
    let pattern = pattern
        .trim()
        .trim_start_matches('&')
        .trim_start_matches("mut ");
    let actual = actual
        .trim()
        .trim_start_matches('&')
        .trim_start_matches("mut ");
    if params.iter().any(|p| p == pattern) {
        if let Some((_, existing)) = map.iter().find(|(name, _)| name == pattern) {
            if existing != actual {
                // Mark the conflict so substitution of the
                // return type can be refused by the caller.
                map.push((format!("${pattern}"), actual.to_string()));
            }
        } else {
            map.push((pattern.to_string(), actual.to_string()));
        }
        return;
    }
    if base_type_name(pattern) != base_type_name(actual) {
        return;
    }
    let mut index = 0;
    while let (Some(p_arg), Some(a_arg)) = (generic_arg(pattern, index), generic_arg(actual, index))
    {
        unify_type_param(&p_arg, &a_arg, params, map);
        index += 1;
    }
    if pattern.starts_with('(') && actual.starts_with('(') {
        let mut index = 0;
        while let (Some(p_elem), Some(a_elem)) =
            (tuple_element(pattern, index), tuple_element(actual, index))
        {
            unify_type_param(&p_elem, &a_elem, params, map);
            index += 1;
        }
    }
}

/// Return type of a generic function call: explicit type
/// arguments bind the parameters in order; otherwise the
/// parameters are inferred by unifying each parameter
/// type against the inferred type of its argument. A
/// parameter that stays unbound (or conflicts) leaves the
/// return type unknown when it mentions that parameter.
fn generic_call_return(
    decl: &DeclInfo,
    explicit: Option<&[String]>,
    arg_types: &[Option<String>],
) -> Option<String> {
    generic_call_return_expected(decl, explicit, arg_types, None)
}

/// As `generic_call_return`, plus the expected result type
/// from context (an annotated binding, a parameter or field
/// type, a list element type): parameters the arguments do
/// not bind are unified from the return pattern against the
/// expected type (`empty_box<T>() -> Box<T>` in a
/// `Box<Point>` position binds T=Point). Argument bindings
/// win; a conflict with the expected type leaves the return
/// unknown, never guessed. (Closure batch 16: the named
/// remainder from batches 11/13/14/15.)
fn generic_call_return_expected(
    decl: &DeclInfo,
    explicit: Option<&[String]>,
    arg_types: &[Option<String>],
    expected: Option<&str>,
) -> Option<String> {
    let ret = decl.ty_name.clone()?;
    if decl.type_params.is_empty() {
        return Some(ret);
    }
    let mut map: Vec<(String, String)> = Vec::new();
    match explicit {
        Some(args) => {
            for (param, arg) in decl.type_params.iter().zip(args.iter()) {
                map.push((param.clone(), arg.clone()));
            }
        }
        None => {
            for ((_, param_ty), arg_ty) in decl.params.iter().zip(arg_types.iter()) {
                if let Some(actual) = arg_ty {
                    unify_type_param(param_ty, actual, &decl.type_params, &mut map);
                }
            }
            if let Some(expected) = expected {
                unify_type_param(&ret, expected, &decl.type_params, &mut map);
            }
        }
    }
    // Refuse when a parameter used in the return type is
    // unbound or was bound inconsistently.
    for param in &decl.type_params {
        let used = substitute_type(&ret, &[(param.clone(), "\u{1}".to_string())]).contains('\u{1}');
        if !used {
            continue;
        }
        if map.iter().any(|(name, _)| name == &format!("${param}")) {
            return None;
        }
        if !map.iter().any(|(name, _)| name == param) {
            return None;
        }
    }
    Some(substitute_type(&ret, &map))
}

/// Type parameters written after a name in a declaration
/// line (`struct Box<T, U> {`), for the token fallback
/// model used while code does not parse.
fn fallback_type_params(detail: &str, name: &str) -> Vec<String> {
    let Some(at) = detail.find(name) else {
        return Vec::new();
    };
    let rest = detail[at + name.len()..].trim_start();
    let Some(inner) = rest.strip_prefix('<') else {
        return Vec::new();
    };
    let Some(end) = inner.find('>') else {
        return Vec::new();
    };
    inner[..end]
        .split(',')
        .map(|part| part.split(':').next().unwrap_or("").trim().to_string())
        .filter(|part| !part.is_empty())
        .collect()
}

fn fn_params(f: &crate::ast::FnDecl) -> Vec<(String, String)> {
    f.params
        .iter()
        .map(|(n, t, _)| (n.clone(), crate::fmt::ty(t)))
        .collect()
}

fn fn_detail(f: &crate::ast::FnDecl) -> String {
    let async_kw = if f.is_async { "async " } else { "" };
    let generics = if f.type_params.is_empty() {
        String::new()
    } else {
        format!(
            "<{}>",
            f.type_params
                .iter()
                .map(|(n, bound)| match bound {
                    Some(b) => format!("{n}: {}", crate::ast::display_bound(b)),
                    None => n.clone(),
                })
                .collect::<Vec<_>>()
                .join(", ")
        )
    };
    let params = fn_params(f)
        .iter()
        .map(|(n, t)| format!("{n}: {t}"))
        .collect::<Vec<_>>()
        .join(", ");
    format!(
        "{async_kw}fn {}{generics}({params}) -> {}",
        f.name,
        crate::fmt::ty(&f.ret)
    )
}

#[allow(clippy::too_many_arguments)]
fn decl_info(
    source: &str,
    name: &str,
    kind: u32,
    item_span: Span,
    detail: String,
    container: Option<String>,
    params: Vec<(String, String)>,
    ty_name: Option<String>,
    is_top: bool,
) -> Option<DeclInfo> {
    if name.starts_with('$') {
        return None;
    }
    let name_span = name_token_span(source, name, item_span)?;
    Some(DeclInfo {
        name: name.to_string(),
        kind,
        name_span,
        detail,
        container,
        params,
        ty_name,
        is_top,
        type_params: Vec::new(),
    })
}

/// Every named declaration in the file: top-level items plus
/// fields, variants, trait/class/impl methods and properties.
fn all_decls(source: &str) -> Vec<DeclInfo> {
    let Some(prog) = parse_doc(source) else {
        return fallback_decls(source);
    };
    let mut out: Vec<DeclInfo> = Vec::new();
    let mut push = |d: Option<DeclInfo>| {
        if let Some(d) = d {
            out.push(d);
        }
    };
    for item in &prog.items {
        match item {
            Item::Import(_, _, _, _) => {}
            Item::Fn(f) => push(decl_info(
                source,
                &f.name,
                12,
                f.span,
                fn_detail(f),
                None,
                fn_params(f),
                type_base_name(&f.ret),
                true,
            )),
            Item::Struct(s) => {
                let fields = s
                    .fields
                    .iter()
                    .map(|(n, t, _)| format!("{n}: {}", crate::fmt::ty(t)))
                    .collect::<Vec<_>>()
                    .join(", ");
                let generics = if s.type_params.is_empty() {
                    String::new()
                } else {
                    format!("<{}>", s.type_params.join(", "))
                };
                push(decl_info(
                    source,
                    &s.name,
                    23,
                    s.span,
                    format!("struct {}{generics} {{ {fields} }}", s.name),
                    None,
                    Vec::new(),
                    Some(s.name.clone()),
                    true,
                ));
                for (name, ty, span) in &s.fields {
                    push(decl_info(
                        source,
                        name,
                        8,
                        *span,
                        format!("{name}: {}", crate::fmt::ty(ty)),
                        Some(s.name.clone()),
                        Vec::new(),
                        type_base_name(ty),
                        false,
                    ));
                }
            }
            Item::Enum(e) => {
                let variants = e
                    .variants
                    .iter()
                    .map(|(n, payload, _)| {
                        if payload.is_empty() {
                            n.clone()
                        } else {
                            format!(
                                "{n}({})",
                                payload
                                    .iter()
                                    .map(crate::fmt::ty)
                                    .collect::<Vec<_>>()
                                    .join(", ")
                            )
                        }
                    })
                    .collect::<Vec<_>>()
                    .join(", ");
                push(decl_info(
                    source,
                    &e.name,
                    10,
                    e.span,
                    format!("enum {} {{ {variants} }}", e.name),
                    None,
                    Vec::new(),
                    Some(e.name.clone()),
                    true,
                ));
                for (name, payload, span) in &e.variants {
                    let params: Vec<(String, String)> = payload
                        .iter()
                        .enumerate()
                        .map(|(i, t)| (format!("arg{}", i + 1), crate::fmt::ty(t)))
                        .collect();
                    let detail = if payload.is_empty() {
                        format!("{}::{name}", e.name)
                    } else {
                        format!(
                            "{}::{name}({})",
                            e.name,
                            payload
                                .iter()
                                .map(crate::fmt::ty)
                                .collect::<Vec<_>>()
                                .join(", ")
                        )
                    };
                    push(decl_info(
                        source,
                        name,
                        22,
                        *span,
                        detail,
                        Some(e.name.clone()),
                        params,
                        Some(e.name.clone()),
                        false,
                    ));
                }
            }
            Item::Const(c) => push(decl_info(
                source,
                &c.name,
                14,
                c.span,
                format!("const {}: {}", c.name, crate::fmt::ty(&c.ty)),
                None,
                Vec::new(),
                type_base_name(&c.ty),
                true,
            )),
            Item::TypeAlias(a) => push(decl_info(
                source,
                &a.name,
                5,
                a.span,
                format!("type {} = {}", a.name, crate::fmt::ty(&a.ty)),
                None,
                Vec::new(),
                type_base_name(&a.ty),
                true,
            )),
            Item::Trait(t) => {
                push(decl_info(
                    source,
                    &t.name,
                    11,
                    t.span,
                    format!("trait {}", t.name),
                    None,
                    Vec::new(),
                    Some(t.name.clone()),
                    true,
                ));
                for m in &t.methods {
                    let params: Vec<(String, String)> = m
                        .params
                        .iter()
                        .map(|(n, ty, _)| (n.clone(), crate::fmt::ty(ty)))
                        .collect();
                    let detail = format!(
                        "{}fn {}({}) -> {}",
                        if m.is_async { "async " } else { "" },
                        m.name,
                        params
                            .iter()
                            .map(|(n, ty)| format!("{n}: {ty}"))
                            .collect::<Vec<_>>()
                            .join(", "),
                        crate::fmt::ty(&m.ret)
                    );
                    push(decl_info(
                        source,
                        &m.name,
                        6,
                        m.span,
                        detail,
                        Some(t.name.clone()),
                        params,
                        type_base_name(&m.ret),
                        false,
                    ));
                }
            }
            Item::Macro(m) => push(decl_info(
                source,
                &m.name,
                12,
                m.span,
                format!("macro {}({})", m.name, m.params.join(", ")),
                None,
                m.params
                    .iter()
                    .map(|p| (p.clone(), String::new()))
                    .collect(),
                None,
                true,
            )),
            Item::Actor(a) => {
                push(decl_info(
                    source,
                    &a.name,
                    5,
                    a.span,
                    format!("actor {}", a.name),
                    None,
                    Vec::new(),
                    Some(a.name.clone()),
                    true,
                ));
                for (name, t, span) in &a.fields {
                    push(decl_info(
                        source,
                        name,
                        8,
                        *span,
                        format!("{name}: {}", crate::fmt::ty(t)),
                        Some(a.name.clone()),
                        Vec::new(),
                        type_base_name(t),
                        false,
                    ));
                }
                for method in &a.methods {
                    if !method.name.starts_with('$') {
                        push(decl_info(
                            source,
                            &method.name,
                            6,
                            method.span,
                            fn_detail(method),
                            Some(a.name.clone()),
                            fn_params(method),
                            type_base_name(&method.ret),
                            false,
                        ));
                    }
                }
            }
            Item::Class(c) => {
                let mut detail = format!("class {}", c.name);
                if let Some((parent, _)) = &c.parent {
                    detail.push_str(&format!(" extends {parent}"));
                }
                if !c.implements.is_empty() {
                    detail.push_str(&format!(
                        " implements {}",
                        c.implements
                            .iter()
                            .map(|(n, _)| n.as_str())
                            .collect::<Vec<_>>()
                            .join(", ")
                    ));
                }
                push(decl_info(
                    source,
                    &c.name,
                    5,
                    c.span,
                    detail,
                    None,
                    Vec::new(),
                    Some(c.name.clone()),
                    true,
                ));
                for field in &c.fields {
                    push(decl_info(
                        source,
                        &field.name,
                        8,
                        field.span,
                        format!(
                            "{} {}: {}",
                            field.vis.keyword(),
                            field.name,
                            crate::fmt::ty(&field.ty)
                        ),
                        Some(c.name.clone()),
                        Vec::new(),
                        type_base_name(&field.ty),
                        false,
                    ));
                }
                for method in &c.methods {
                    let f = &method.decl;
                    if let Some(prop) = f
                        .name
                        .strip_prefix("$get$")
                        .or_else(|| f.name.strip_prefix("$set$"))
                    {
                        push(decl_info(
                            source,
                            prop,
                            7,
                            f.span,
                            format!(
                                "{} {prop}: {}",
                                method.vis.keyword(),
                                crate::fmt::ty(&f.ret)
                            ),
                            Some(c.name.clone()),
                            Vec::new(),
                            type_base_name(&f.ret),
                            false,
                        ));
                    } else {
                        push(decl_info(
                            source,
                            &f.name,
                            6,
                            f.span,
                            fn_detail(f),
                            Some(c.name.clone()),
                            fn_params(f),
                            type_base_name(&f.ret),
                            false,
                        ));
                    }
                }
            }
            Item::Impl(im) => {
                for m in &im.methods {
                    push(decl_info(
                        source,
                        &m.name,
                        6,
                        m.span,
                        fn_detail(m),
                        Some(im.type_name.clone()),
                        fn_params(m),
                        type_base_name(&m.ret),
                        false,
                    ));
                }
            }
        }
    }
    // Closure batch 11: record generic type parameters on
    // the declarations that carry them, matched by name
    // token span so overloads do not share parameters.
    let mut generic_decls: Vec<(String, Span, Vec<String>)> = Vec::new();
    for item in &prog.items {
        match item {
            Item::Fn(f) => generic_decls.push((
                f.name.clone(),
                f.span,
                f.type_params.iter().map(|(n, _)| n.clone()).collect(),
            )),
            Item::Struct(s) => generic_decls.push((s.name.clone(), s.span, s.type_params.clone())),
            Item::Enum(e) => generic_decls.push((e.name.clone(), e.span, e.type_params.clone())),
            Item::Trait(tr) => {
                generic_decls.push((tr.name.clone(), tr.span, tr.type_params.clone()));
                for m in &tr.methods {
                    generic_decls.push((m.name.clone(), m.span, Vec::new()));
                }
            }
            Item::Actor(a) => {
                generic_decls.push((a.name.clone(), a.span, a.type_params.clone()));
                for m in &a.methods {
                    generic_decls.push((
                        m.name.clone(),
                        m.span,
                        m.type_params.iter().map(|(n, _)| n.clone()).collect(),
                    ));
                }
            }
            Item::Class(c) => {
                generic_decls.push((
                    c.name.clone(),
                    c.span,
                    c.type_params.iter().map(|(n, _)| n.clone()).collect(),
                ));
                for method in &c.methods {
                    generic_decls.push((
                        method.decl.name.clone(),
                        method.decl.span,
                        method
                            .decl
                            .type_params
                            .iter()
                            .map(|(n, _)| n.clone())
                            .collect(),
                    ));
                }
            }
            Item::Impl(im) => {
                for m in &im.methods {
                    generic_decls.push((
                        m.name.clone(),
                        m.span,
                        m.type_params.iter().map(|(n, _)| n.clone()).collect(),
                    ));
                }
            }
            _ => {}
        }
    }
    for (name, span, params) in generic_decls {
        if params.is_empty() {
            continue;
        }
        if let Some(name_span) = name_token_span(source, &name, span) {
            if let Some(decl) = out
                .iter_mut()
                .find(|d| d.name == name && d.name_span == name_span)
            {
                decl.type_params = params;
            }
        }
    }
    out
}

/// Span of the `}` matching the first `{` at or after `from`.
fn brace_end_span(source: &str, from: Span) -> Span {
    let toks = tokens_of(source);
    let mut depth = 0usize;
    let mut seen_open = false;
    for t in &toks {
        if !span_le(from, t.span) {
            continue;
        }
        match t.tok {
            Tok::LBrace => {
                depth += 1;
                seen_open = true;
            }
            Tok::RBrace => {
                if seen_open {
                    depth -= 1;
                    if depth == 0 {
                        return t.span;
                    }
                }
            }
            Tok::Eof => return t.span,
            _ => {}
        }
    }
    Span::new(usize::MAX / 2, 1)
}

/// Approximate end span of an expression starting at `from`:
/// the token before the first top-level `,`, `;`, `)`, `]` or
/// `}` that closes the surrounding construct.
fn expr_end_span(source: &str, from: Span) -> Span {
    let toks = tokens_of(source);
    let mut depth = 0i64;
    let mut last = from;
    for t in &toks {
        if !span_le(from, t.span) {
            continue;
        }
        match t.tok {
            Tok::LParen | Tok::LBrace | Tok::LBracket => depth += 1,
            Tok::RParen | Tok::RBrace | Tok::RBracket => {
                if depth == 0 {
                    break;
                }
                depth -= 1;
            }
            Tok::Comma | Tok::Semi if depth == 0 => break,
            Tok::Eof => break,
            _ => {}
        }
        last = t.span;
    }
    last
}

/// Span just after the `;` ending the statement at `from`
/// (where a `let` binding becomes visible), or `from` itself.
fn after_semi_span(source: &str, from: Span) -> Span {
    let toks = tokens_of(source);
    let mut depth = 0i64;
    for (i, t) in toks.iter().enumerate() {
        if !span_le(from, t.span) {
            continue;
        }
        match t.tok {
            Tok::LParen | Tok::LBrace | Tok::LBracket => depth += 1,
            Tok::RParen | Tok::RBrace | Tok::RBracket => depth -= 1,
            Tok::Semi if depth == 0 => {
                return toks.get(i + 1).map(|n| n.span).unwrap_or(t.span);
            }
            Tok::Eof => break,
            _ => {}
        }
    }
    from
}

fn pattern_bindings(pattern: &Pattern, out: &mut Vec<String>) {
    match pattern {
        Pattern::Binding(name) => out.push(name.clone()),
        Pattern::Variant(_, subs) => {
            for part in subs {
                pattern_bindings(part, out);
            }
        }
        Pattern::Tuple(parts) | Pattern::Or(parts) => {
            for part in parts {
                pattern_bindings(part, out);
            }
        }
        Pattern::At(name, inner) => {
            out.push(name.clone());
            pattern_bindings(inner, out);
        }
        Pattern::Struct { fields, .. } => {
            for (_, sub) in fields {
                pattern_bindings(sub, out);
            }
        }
        Pattern::Wildcard | Pattern::Literal(_) | Pattern::Range { .. } => {}
    }
}

/// First identifier token `name` in `[from, to)`.
fn ident_span_between(source: &str, name: &str, from: Span, to: Span) -> Option<Span> {
    tokens_of(source).into_iter().find_map(|t| match &t.tok {
        Tok::Ident(n) if n == name && span_le(from, t.span) && !span_le(to, t.span) => Some(t.span),
        _ => None,
    })
}

/// Element `index` of a tuple full type `(A, B)`.
fn tuple_element(full: &str, index: usize) -> Option<String> {
    let inner = full.trim().strip_prefix('(')?.strip_suffix(')')?;
    let mut depth = 0i32;
    let mut parts: Vec<String> = Vec::new();
    let mut cur = String::new();
    for ch in inner.chars() {
        match ch {
            '<' | '(' => {
                depth += 1;
                cur.push(ch);
            }
            '>' | ')' => {
                depth -= 1;
                cur.push(ch);
            }
            ',' if depth == 0 => {
                parts.push(cur.trim().to_string());
                cur = String::new();
            }
            _ => cur.push(ch),
        }
    }
    if !cur.trim().is_empty() {
        parts.push(cur.trim().to_string());
    }
    parts.get(index).cloned()
}

/// Inferred full type of an expression, for receiver
/// inference beyond annotations: literals, struct
/// literals, another local, field and method chains,
/// index element, call return (top-level, method, and
/// `Type::Variant` / `Option::Some` constructors), list
/// and tuple literals, `await`/`?` unwrapping, and
/// if/match arms that agree. Unknown stays unknown --
/// never guessed.
fn infer_expr_type(
    expr: &Expr,
    decls: &[DeclInfo],
    locals: &[LocalInfo],
    pos: Span,
) -> Option<String> {
    infer_expr_type_expected(expr, decls, locals, pos, None)
}

/// `infer_expr_type` with an expected type from context,
/// threaded into generic calls (their parameters bind from
/// the expected return), call arguments (parameter types),
/// struct-literal fields, list/tuple elements and if arms.
fn infer_expr_type_expected(
    expr: &Expr,
    decls: &[DeclInfo],
    locals: &[LocalInfo],
    pos: Span,
    expected: Option<&str>,
) -> Option<String> {
    match &expr.kind {
        ExprKind::Int(_) => Some("Int".into()),
        ExprKind::Float(_) => Some("Float".into()),
        ExprKind::Str(_) => Some("String".into()),
        ExprKind::Bool(_) => Some("Bool".into()),
        ExprKind::Num(value) => Some(value.type_name().into()),
        ExprKind::StructLit(name, fields) => {
            // A generic struct literal takes its type
            // arguments from the field values
            // (`Box { value: p }` -> `Box<Point>`).
            let container = decls.iter().find(|d| d.is_top && &d.name == name);
            match container {
                Some(container) if !container.type_params.is_empty() => {
                    let mut map: Vec<(String, String)> = Vec::new();
                    if let Some(expected) = expected {
                        unify_type_param(
                            &format!("{name}<{}>", container.type_params.join(", ")),
                            expected,
                            &container.type_params,
                            &mut map,
                        );
                    }
                    for (field, value, _) in fields {
                        if let Some(member) = member_decl(decls, name, field) {
                            let field_expected = member
                                .ty_name
                                .as_ref()
                                .map(|pattern| substitute_type(pattern, &map));
                            if let (Some(pattern), Some(actual)) = (
                                member.ty_name.as_ref(),
                                infer_expr_type_expected(
                                    value,
                                    decls,
                                    locals,
                                    pos,
                                    field_expected.as_deref(),
                                ),
                            ) {
                                unify_type_param(
                                    pattern,
                                    &actual,
                                    &container.type_params,
                                    &mut map,
                                );
                            }
                        }
                    }
                    let mut args: Vec<String> = Vec::new();
                    for param in &container.type_params {
                        match map.iter().find(|(n, _)| n == param) {
                            Some((_, value))
                                if !map.iter().any(|(n, _)| n == &format!("${param}")) =>
                            {
                                args.push(value.clone())
                            }
                            _ => return Some(name.clone()),
                        }
                    }
                    Some(format!("{name}<{}>", args.join(", ")))
                }
                _ => Some(name.clone()),
            }
        }
        ExprKind::Name(name) => local_at(locals, name, pos)
            .and_then(|l| l.ty_name)
            .or_else(|| {
                decls
                    .iter()
                    .find(|d| d.is_top && &d.name == name)
                    .and_then(|d| d.ty_name.clone())
            }),
        ExprKind::Field(inner, field) => {
            let recv = infer_expr_type(inner, decls, locals, pos)?;
            let member = member_decl(decls, &base_type_name(&recv), field)?;
            member_type_substituted(decls, &recv, &member)
        }
        ExprKind::Index(inner, _) => {
            let recv = infer_expr_type(inner, decls, locals, pos)?;
            element_type(&recv)
        }
        ExprKind::ListLit(items) => {
            let elem_expected = expected.and_then(|e| generic_arg(e, 0));
            let elem = items.first().and_then(|item| {
                infer_expr_type_expected(item, decls, locals, pos, elem_expected.as_deref())
            })?;
            Some(format!("List<{elem}>"))
        }
        ExprKind::TupleLit(items) => {
            let mut parts: Vec<String> = Vec::new();
            for (index, item) in items.iter().enumerate() {
                let elem_expected = expected.and_then(|e| tuple_element(e, index));
                parts.push(infer_expr_type_expected(
                    item,
                    decls,
                    locals,
                    pos,
                    elem_expected.as_deref(),
                )?);
            }
            Some(format!("({})", parts.join(", ")))
        }
        ExprKind::Call(callee, args) => match &callee.kind {
            ExprKind::Name(name) => decls
                .iter()
                .find(|d| d.is_top && &d.name == name)
                .and_then(|d| {
                    // Generic function: infer its type
                    // parameters from the argument types and
                    // the expected return type; arguments in
                    // turn see their parameter type (with
                    // parameters the expected return already
                    // binds substituted) as their expected
                    // type.
                    let mut outer_map: Vec<(String, String)> = Vec::new();
                    if let (Some(expected), Some(ret)) = (expected, d.ty_name.as_ref()) {
                        unify_type_param(ret, expected, &d.type_params, &mut outer_map);
                    }
                    let arg_types: Vec<Option<String>> = args
                        .iter()
                        .enumerate()
                        .map(|(index, a)| {
                            let param_expected = d
                                .params
                                .get(index)
                                .map(|(_, pattern)| substitute_type(pattern, &outer_map));
                            let usable = param_expected.as_deref().filter(|pattern| {
                                !d.type_params.iter().any(|param| {
                                    substitute_type(pattern, &[(param.clone(), "\u{1}".into())])
                                        .contains('\u{1}')
                                })
                            });
                            infer_expr_type_expected(a, decls, locals, pos, usable)
                        })
                        .collect();
                    generic_call_return_expected(d, None, &arg_types, expected)
                })
                .or_else(|| {
                    // A struct/class name called as a
                    // constructor constructs that type.
                    decls
                        .iter()
                        .find(|d| d.is_top && &d.name == name && matches!(d.kind, 23 | 5))
                        .map(|d| d.name.clone())
                }),
            ExprKind::Qualified(parts) if parts.len() == 2 => {
                if parts[0] == "Option" && parts[1] == "Some" {
                    let elem = args
                        .first()
                        .and_then(|a| infer_expr_type(a, decls, locals, pos))?;
                    Some(format!("Option<{elem}>"))
                } else if parts[0] == "Result" && (parts[1] == "Ok" || parts[1] == "Err") {
                    let elem = args
                        .first()
                        .and_then(|a| infer_expr_type(a, decls, locals, pos))?;
                    if parts[1] == "Ok" {
                        Some(format!("Result<{elem}, String>"))
                    } else {
                        Some(format!("Result<Int, {elem}>"))
                    }
                } else {
                    // Type::Variant(...) / Type::assoc(...)
                    // constructs or returns the type when the
                    // member has no recorded return type. A
                    // generic enum variant takes its type
                    // arguments from the payload values.
                    match member_decl(decls, &parts[0], &parts[1]) {
                        Some(member) => {
                            let container = decls.iter().find(|d| d.is_top && d.name == parts[0]);
                            if let Some(container) = container {
                                if !container.type_params.is_empty() && member.kind == 22 {
                                    let mut map: Vec<(String, String)> = Vec::new();
                                    for ((_, pattern), arg) in member.params.iter().zip(args.iter())
                                    {
                                        if let Some(actual) =
                                            infer_expr_type(arg, decls, locals, pos)
                                        {
                                            unify_type_param(
                                                pattern,
                                                &actual,
                                                &container.type_params,
                                                &mut map,
                                            );
                                        }
                                    }
                                    let mut type_args: Vec<String> = Vec::new();
                                    let mut complete = true;
                                    for param in &container.type_params {
                                        match map.iter().find(|(n, _)| n == param) {
                                            Some((_, value)) => type_args.push(value.clone()),
                                            None => complete = false,
                                        }
                                    }
                                    if complete {
                                        return Some(format!(
                                            "{}<{}>",
                                            parts[0],
                                            type_args.join(", ")
                                        ));
                                    }
                                }
                            }
                            member.ty_name.or_else(|| Some(parts[0].clone()))
                        }
                        None => Some(parts[0].clone()),
                    }
                }
            }
            ExprKind::Field(inner, method) => {
                let recv = infer_expr_type(inner, decls, locals, pos)?;
                let base = base_type_name(&recv);
                if let Some(decl) = member_decl(decls, &base, method) {
                    // Substitute the receiver's type
                    // arguments, then infer any generic
                    // method parameters from the arguments.
                    let map = receiver_type_map(decls, &recv);
                    let mut method_decl = decl.clone();
                    method_decl.ty_name = decl.ty_name.as_ref().map(|ty| substitute_type(ty, &map));
                    method_decl.params = decl
                        .params
                        .iter()
                        .map(|(n, ty)| (n.clone(), substitute_type(ty, &map)))
                        .collect();
                    let arg_types: Vec<Option<String>> = args
                        .iter()
                        .map(|a| infer_expr_type(a, decls, locals, pos))
                        .collect();
                    return generic_call_return_expected(&method_decl, None, &arg_types, expected);
                }
                // Builtin methods with a known result type.
                match (base.as_str(), method.as_str()) {
                    ("String", "len" | "byte_at") => Some("Int".into()),
                    ("String", "slice" | "trim" | "upper" | "lower" | "repeat") => {
                        Some("String".into())
                    }
                    ("String", "contains" | "starts_with" | "ends_with" | "is_empty") => {
                        Some("Bool".into())
                    }
                    ("List", "len") => Some("Int".into()),
                    ("List", "is_empty" | "contains") => Some("Bool".into()),
                    ("List", "pop" | "get") => {
                        generic_arg(&recv, 0).map(|e| format!("Option<{e}>"))
                    }
                    ("Channel", "recv" | "try_recv") => generic_arg(&recv, 0),
                    ("Generator", "next") => generic_arg(&recv, 0).map(|e| format!("Option<{e}>")),
                    ("Generator", "collect") => generic_arg(&recv, 0).map(|e| format!("List<{e}>")),
                    ("Task", "join") => generic_arg(&recv, 0),
                    _ => None,
                }
            }
            _ => None,
        },
        ExprKind::GenericCall(name, type_args, _) => {
            // Explicit type arguments substitute through
            // the whole return type (`wrap<Point>(p)` ->
            // `List<Point>`, `pair<Point, Int>(..)` ->
            // `Pair<Point, Int>`), not only a bare `T`.
            let decl = decls.iter().find(|d| d.is_top && &d.name == name)?;
            let explicit: Vec<String> = type_args.iter().filter_map(type_base_name).collect();
            if explicit.len() != type_args.len() {
                return decl.ty_name.clone();
            }
            generic_call_return(decl, Some(&explicit), &[])
        }
        ExprKind::Await(inner) => {
            let inner_ty = infer_expr_type(inner, decls, locals, pos)?;
            if base_type_name(&inner_ty) == "Task" {
                generic_arg(&inner_ty, 0)
            } else {
                Some(inner_ty)
            }
        }
        ExprKind::Try(inner) => {
            let inner_ty = infer_expr_type(inner, decls, locals, pos)?;
            element_type(&inner_ty).or(Some(inner_ty))
        }
        ExprKind::Unary(_, inner) => infer_expr_type(inner, decls, locals, pos),
        ExprKind::Binary(op, a, b) => {
            use crate::ast::BinOp;
            match op {
                BinOp::Eq
                | BinOp::NotEq
                | BinOp::Lt
                | BinOp::Le
                | BinOp::Gt
                | BinOp::Ge
                | BinOp::And
                | BinOp::Or => Some("Bool".into()),
                BinOp::Add => {
                    let ta = infer_expr_type(a, decls, locals, pos);
                    if ta.as_deref() == Some("String") {
                        Some("String".into())
                    } else {
                        ta.or_else(|| infer_expr_type(b, decls, locals, pos))
                    }
                }
                _ => infer_expr_type(a, decls, locals, pos)
                    .or_else(|| infer_expr_type(b, decls, locals, pos)),
            }
        }
        ExprKind::If(_, then, els) => {
            let then_ty = then
                .tail
                .as_ref()
                .and_then(|t| infer_expr_type_expected(t, decls, locals, pos, expected))?;
            let else_ty = els
                .tail
                .as_ref()
                .and_then(|t| infer_expr_type_expected(t, decls, locals, pos, expected))?;
            if then_ty == else_ty {
                Some(then_ty)
            } else {
                None
            }
        }
        ExprKind::Coalesce(a, b) => {
            let ta = infer_expr_type(a, decls, locals, pos)?;
            element_type(&ta).or_else(|| infer_expr_type(b, decls, locals, pos))
        }
        // Formatter-only node; a normal parse (what the
        // LSP infers over) desugars the pipeline to a call.
        ExprKind::Pipeline(_, _) => None,
        ExprKind::SafeNav(inner, field, args) => {
            let recv = infer_expr_type(inner, decls, locals, pos)?;
            let base = base_type_name(&recv);
            let elem = element_type(&recv).unwrap_or(recv);
            let member = member_decl(decls, &base_type_name(&elem), field)?;
            let member_ty = member_type_substituted(decls, &elem, &member)?;
            let _ = (base, args);
            Some(format!("Option<{member_ty}>"))
        }
        _ => None,
    }
}

/// Types for pattern bindings from the scrutinee type
/// (match arms, if-let / while-let chains, guard-let and
/// let-pattern, closure batch 15): a plain binding takes
/// it whole, `Some(x)` / `Ok(x)` / `Err(x)` unwrap it, an
/// enum variant binding takes the variant payload type, a
/// struct pattern field takes the field type, tuple parts
/// take element types. Generic scrutinees substitute
/// (`Box<Point> { value }` binds `value: Point`, a
/// `Wrap<T>` variant payload `T` binds the argument), and
/// every or-pattern alternative contributes its bindings
/// (the first alternative that types a name wins; the
/// checker requires the same names in each).
fn pattern_binding_types(
    pattern: &crate::ast::Pattern,
    scrut_ty: Option<&str>,
    decls: &[DeclInfo],
    out: &mut Vec<(String, String)>,
) {
    use crate::ast::Pattern;
    match pattern {
        Pattern::Binding(name) => {
            if let Some(ty) = scrut_ty {
                out.push((name.clone(), ty.to_string()));
            }
        }
        Pattern::At(name, inner) => {
            if let Some(ty) = scrut_ty {
                out.push((name.clone(), ty.to_string()));
            }
            pattern_binding_types(inner, scrut_ty, decls, out);
        }
        Pattern::Variant(variant, names) => {
            let Some(ty) = scrut_ty else { return };
            let payload: Vec<Option<String>> = match variant.as_str() {
                "Some" => vec![generic_arg(ty, 0)],
                "Ok" => vec![generic_arg(ty, 0)],
                "Err" => vec![generic_arg(ty, 1)],
                _ => {
                    // Variant payload types live in the
                    // declaration's params (its detail is
                    // `Wrap::Full(T)`, not a tuple type).
                    let params = member_decl(decls, &base_type_name(ty), variant)
                        .map(|d| d.params)
                        .unwrap_or_default();
                    let map = receiver_type_map(decls, ty);
                    (0..names.len())
                        .map(|i| {
                            params
                                .get(i)
                                .map(|(_, payload)| substitute_type(payload, &map))
                        })
                        .collect()
                }
            };
            for (sub, payload_ty) in names.iter().zip(payload) {
                pattern_binding_types(sub, payload_ty.as_deref(), decls, out);
            }
        }
        Pattern::Struct { name, fields, .. } => {
            // Substitute the scrutinee's type arguments
            // when it names this struct (`Box<Point>`).
            let map = match scrut_ty {
                Some(ty) if base_type_name(ty) == *name => receiver_type_map(decls, ty),
                _ => Vec::new(),
            };
            for (field, sub) in fields {
                let field_ty = member_decl(decls, name, field)
                    .and_then(|d| d.ty_name)
                    .map(|ty| substitute_type(&ty, &map));
                pattern_binding_types(sub, field_ty.as_deref(), decls, out);
            }
        }
        Pattern::Tuple(parts) => {
            for (index, sub) in parts.iter().enumerate() {
                let elem = scrut_ty.and_then(|ty| tuple_element(ty, index));
                pattern_binding_types(sub, elem.as_deref(), decls, out);
            }
        }
        Pattern::Or(parts) => {
            for part in parts {
                pattern_binding_types(part, scrut_ty, decls, out);
            }
        }
        _ => {}
    }
}

/// Push one local per name a pattern binds, typed by
/// `pattern_binding_types` against the scrutinee type.
/// `label` names the construct in hover detail ("match
/// binding", "if-let binding", ...). Binding name spans
/// are searched from `search_from` (advancing past each
/// found name, so chained segments and repeated names in
/// or-patterns resolve in textual order) up to
/// `search_to`; the local is in scope
/// `scope_start..=scope_end` and at its own name span.
#[allow(clippy::too_many_arguments)]
fn push_pattern_locals(
    source: &str,
    pattern: &crate::ast::Pattern,
    scrut_ty: Option<&str>,
    decls: &[DeclInfo],
    label: &str,
    search_from: Span,
    search_to: Span,
    scope_start: Span,
    scope_end: Span,
    out: &mut Vec<LocalInfo>,
) {
    let mut binding_types: Vec<(String, String)> = Vec::new();
    pattern_binding_types(pattern, scrut_ty, decls, &mut binding_types);
    let mut names = Vec::new();
    pattern_bindings(pattern, &mut names);
    let mut cursor = search_from;
    for name in names {
        if name == "_" {
            continue;
        }
        let name_span = ident_span_between(source, &name, cursor, search_to).unwrap_or(search_from);
        cursor = Span::new(name_span.line, name_span.col + name.chars().count());
        let binding_ty = binding_types
            .iter()
            .find(|(n, _)| n == &name)
            .map(|(_, t)| t.clone());
        out.push(LocalInfo {
            name: name.clone(),
            name_span,
            detail: match &binding_ty {
                Some(t) => format!("{label} {name}: {t}"),
                None => format!("{label} {name}"),
            },
            ty_name: binding_ty,
            scope_start,
            scope_end,
        });
    }
}

/// Locals for an if-let / while-let chain (closure batch
/// 15): each pattern segment binds against its scrutinee
/// type, and later segments see earlier bindings (their
/// scrutinees are inferred after the earlier locals are
/// pushed). The bindings scope over the then/body block
/// only, never the else block.
fn let_chain_locals(
    source: &str,
    segs: &[LetChainSeg],
    label: &str,
    search_from: Span,
    body: &Block,
    decls: &[DeclInfo],
    out: &mut Vec<LocalInfo>,
) {
    let body_end = brace_end_span(source, body.span);
    let mut cursor = search_from;
    for seg in segs {
        match seg {
            LetChainSeg::Pattern(pattern, scrut, _) => {
                expr_locals(source, scrut, decls, out);
                let scrut_ty = infer_expr_type(scrut, decls, out, scrut.span);
                let before = out.len();
                push_pattern_locals(
                    source,
                    pattern,
                    scrut_ty.as_deref(),
                    decls,
                    label,
                    cursor,
                    body.span,
                    body.span,
                    body_end,
                    out,
                );
                if out.len() > before {
                    let last = &out[out.len() - 1];
                    cursor = Span::new(
                        last.name_span.line,
                        last.name_span.col + last.name.chars().count(),
                    );
                }
            }
            LetChainSeg::Cond(cond) => expr_locals(source, cond, decls, out),
        }
    }
}

fn collect_locals(source: &str) -> Vec<LocalInfo> {
    collect_locals_with(source, &all_decls(source))
}

/// Locals with initializer types inferred against
/// `decls`, which may include imported declarations
/// (closure batch 14: cross-file type inference, so
/// `let b = make_box(p); b.value` types `b` from an
/// imported generic function).
fn collect_locals_with(source: &str, decls: &[DeclInfo]) -> Vec<LocalInfo> {
    let Some(prog) = parse_doc(source) else {
        return fallback_locals_with(source, decls);
    };
    let decls = decls.to_vec();
    let mut out = Vec::new();
    for item in &prog.items {
        match item {
            Item::Fn(f) => fn_locals(source, f, &decls, &mut out),
            Item::Impl(im) => {
                for m in &im.methods {
                    fn_locals(source, m, &decls, &mut out);
                }
            }
            Item::Class(c) => {
                for method in &c.methods {
                    fn_locals(source, &method.decl, &decls, &mut out);
                }
            }
            _ => {}
        }
    }
    out
}

fn fn_locals(source: &str, f: &crate::ast::FnDecl, decls: &[DeclInfo], out: &mut Vec<LocalInfo>) {
    let body_end = brace_end_span(source, f.body.span);
    for (name, _) in &f.type_params {
        if let Some(name_span) = name_token_span(source, name, f.span) {
            out.push(LocalInfo {
                name: name.clone(),
                name_span,
                detail: format!("type parameter {name}"),
                ty_name: None,
                scope_start: f.span,
                scope_end: body_end,
            });
        }
    }
    for (name, ty, span) in &f.params {
        if name.starts_with('$') {
            continue;
        }
        out.push(LocalInfo {
            name: name.clone(),
            name_span: *span,
            detail: format!("parameter {name}: {}", crate::fmt::ty(ty)),
            ty_name: type_base_name(ty),
            scope_start: f.body.span,
            scope_end: body_end,
        });
    }
    block_locals(source, &f.body, decls, out);
}

fn block_locals(source: &str, block: &Block, decls: &[DeclInfo], out: &mut Vec<LocalInfo>) {
    let end = brace_end_span(source, block.span);
    for stmt in &block.stmts {
        stmt_locals(source, stmt, end, decls, out);
    }
    if let Some(tail) = &block.tail {
        expr_locals(source, tail, decls, out);
    }
}

fn stmt_locals(
    source: &str,
    stmt: &Stmt,
    block_end: Span,
    decls: &[DeclInfo],
    out: &mut Vec<LocalInfo>,
) {
    match stmt {
        Stmt::Let {
            name,
            span,
            mutable,
            ty,
            value,
        } => {
            expr_locals(source, value, decls, out);
            if let Some(name_span) = name_token_span(source, name, *span) {
                let kw = if *mutable { "var" } else { "let" };
                // Receiver inference beyond annotations: an
                // unannotated binding takes the inferred type
                // of its initializer (struct literal, call
                // return, field/method/index chain, another
                // local, list literal, ...).
                let inferred = ty
                    .as_ref()
                    .and_then(type_base_name)
                    .or_else(|| infer_expr_type(value, decls, out, *span));
                let detail = match (&ty, &inferred) {
                    (Some(t), _) => format!("{kw} {name}: {}", crate::fmt::ty(t)),
                    (None, Some(t)) => format!("{kw} {name}: {t}"),
                    (None, None) => format!("{kw} {name}"),
                };
                out.push(LocalInfo {
                    name: name.clone(),
                    name_span,
                    detail,
                    ty_name: inferred,
                    scope_start: after_semi_span(source, *span),
                    scope_end: block_end,
                });
            }
        }
        Stmt::LetTuple {
            names,
            span,
            mutable,
            value,
        } => {
            expr_locals(source, value, decls, out);
            let tuple_ty = infer_expr_type(value, decls, out, *span);
            let mut from = *span;
            for (index, name) in names.iter().enumerate() {
                if let Some(name_span) = name_token_span(source, name, from) {
                    let elem_ty = tuple_ty.as_deref().and_then(|t| tuple_element(t, index));
                    out.push(LocalInfo {
                        name: name.clone(),
                        name_span,
                        detail: match &elem_ty {
                            Some(t) => {
                                format!("{} {name}: {t}", if *mutable { "var" } else { "let" })
                            }
                            None => format!("{} {name}", if *mutable { "var" } else { "let" }),
                        },
                        ty_name: elem_ty,
                        scope_start: after_semi_span(source, *span),
                        scope_end: block_end,
                    });
                    from = Span::new(name_span.line, name_span.col + name.chars().count());
                }
            }
        }
        Stmt::For {
            name,
            span,
            from,
            to,
            body,
            ..
        } => {
            expr_locals(source, from, decls, out);
            expr_locals(source, to, decls, out);
            if let Some(name_span) = name_token_span(source, name, *span) {
                out.push(LocalInfo {
                    name: name.clone(),
                    name_span,
                    detail: format!("for {name}: Int"),
                    ty_name: Some("Int".into()),
                    scope_start: body.span,
                    scope_end: brace_end_span(source, body.span),
                });
            }
            block_locals(source, body, decls, out);
        }
        Stmt::ForEach {
            name,
            pattern,
            span,
            iter,
            body,
            ..
        } => {
            expr_locals(source, iter, decls, out);
            // Closure63-a: each pattern binding is a
            // local of the body (its sub-type is not
            // inferred here).
            if let Some(pat) = pattern {
                for bname in pat.binding_names() {
                    if let Some(name_span) = name_token_span(source, &bname, *span) {
                        out.push(LocalInfo {
                            name: bname.clone(),
                            name_span,
                            detail: format!("for {bname}"),
                            ty_name: None,
                            scope_start: body.span,
                            scope_end: brace_end_span(source, body.span),
                        });
                    }
                }
            } else if let Some(name_span) = name_token_span(source, name, *span) {
                let elem = infer_expr_type(iter, decls, out, *span).and_then(|t| element_type(&t));
                out.push(LocalInfo {
                    name: name.clone(),
                    name_span,
                    detail: match &elem {
                        Some(t) => format!("for {name}: {t}"),
                        None => format!("for {name}"),
                    },
                    ty_name: elem,
                    scope_start: body.span,
                    scope_end: brace_end_span(source, body.span),
                });
            }
            block_locals(source, body, decls, out);
        }
        Stmt::If {
            cond, then, els, ..
        } => {
            expr_locals(source, cond, decls, out);
            block_locals(source, then, decls, out);
            if let Some(boxed) = els {
                match &**boxed {
                    StmtOrBlock::Block(b) => block_locals(source, b, decls, out),
                    StmtOrBlock::If(inner) => stmt_locals(source, inner, block_end, decls, out),
                }
            }
        }
        Stmt::While { cond, body, .. } => {
            expr_locals(source, cond, decls, out);
            block_locals(source, body, decls, out);
        }
        Stmt::Assign { place, value, .. } => {
            expr_locals(source, place, decls, out);
            expr_locals(source, value, decls, out);
        }
        Stmt::Return(value, _) => {
            if let Some(value) = value {
                expr_locals(source, value, decls, out);
            }
        }
        Stmt::Expr(expr) => expr_locals(source, expr, decls, out),
        Stmt::Break(_, _) | Stmt::Continue(_, _) => {}
        // Guard-let / if-let / while-let / let-pattern as
        // written (a normal parse desugars them to match,
        // whose bindings are typed above; these arms keep
        // the same typing if a source-preserving parse
        // ever feeds locals, batch 15).
        Stmt::GuardLet {
            name,
            span,
            value,
            els,
        } => {
            expr_locals(source, value, decls, out);
            let value_ty = infer_expr_type(value, decls, out, *span)
                .and_then(|ty| generic_arg(&ty, 0).or(Some(ty)));
            if let Some(name_span) = name_token_span(source, name, *span) {
                out.push(LocalInfo {
                    name: name.clone(),
                    name_span,
                    detail: match &value_ty {
                        Some(t) => format!("guard binding {name}: {t}"),
                        None => format!("guard binding {name}"),
                    },
                    ty_name: value_ty,
                    scope_start: after_semi_span(source, *span),
                    scope_end: block_end,
                });
            }
            for s in &els.stmts {
                stmt_locals(source, s, block_end, decls, out);
            }
        }
        Stmt::IfLet {
            segs,
            then,
            els,
            span,
        } => {
            let_chain_locals(source, segs, "if-let binding", *span, then, decls, out);
            block_locals(source, then, decls, out);
            if let Some(boxed) = els {
                match &**boxed {
                    StmtOrBlock::Block(b) => block_locals(source, b, decls, out),
                    StmtOrBlock::If(inner) => stmt_locals(source, inner, block_end, decls, out),
                }
            }
        }
        Stmt::WhileLet {
            segs, body, span, ..
        } => {
            let_chain_locals(source, segs, "while-let binding", *span, body, decls, out);
            block_locals(source, body, decls, out);
        }
        Stmt::LetPattern {
            pattern,
            value,
            els,
            span,
            ..
        } => {
            expr_locals(source, value, decls, out);
            let value_ty = infer_expr_type(value, decls, out, *span);
            push_pattern_locals(
                source,
                pattern,
                value_ty.as_deref(),
                decls,
                "let binding",
                *span,
                after_semi_span(source, *span),
                after_semi_span(source, *span),
                block_end,
                out,
            );
            if let Some(els) = els {
                block_locals(source, els, decls, out);
            }
        }
        Stmt::LocalFn(decl) => {
            for s in &decl.body.stmts {
                stmt_locals(source, s, block_end, decls, out);
            }
        }
    }
}

fn expr_locals(source: &str, expr: &Expr, decls: &[DeclInfo], out: &mut Vec<LocalInfo>) {
    match &expr.kind {
        ExprKind::Unary(_, inner)
        | ExprKind::Field(inner, _)
        | ExprKind::Try(inner)
        | ExprKind::Await(inner) => expr_locals(source, inner, decls, out),
        ExprKind::Binary(_, a, b) | ExprKind::Index(a, b) => {
            expr_locals(source, a, decls, out);
            expr_locals(source, b, decls, out);
        }
        ExprKind::Call(callee, args) => {
            expr_locals(source, callee, decls, out);
            for arg in args {
                expr_locals(source, arg, decls, out);
            }
        }
        ExprKind::GenericCall(_, _, args) => {
            for arg in args {
                expr_locals(source, arg, decls, out);
            }
        }
        ExprKind::StructLit(_, fields) => {
            for (_, value, _) in fields {
                expr_locals(source, value, decls, out);
            }
        }
        ExprKind::ListLit(items) | ExprKind::TupleLit(items) => {
            for item in items {
                expr_locals(source, item, decls, out);
            }
        }
        ExprKind::Lambda { params, body, .. } | ExprKind::AsyncLambda { params, body, .. } => {
            let end = match &body.kind {
                ExprKind::Block(block) => brace_end_span(source, block.span),
                _ => expr_end_span(source, body.span),
            };
            for (name, ty, span) in params {
                out.push(LocalInfo {
                    name: name.clone(),
                    name_span: *span,
                    detail: match ty {
                        Some(t) => format!("parameter {name}: {}", crate::fmt::ty(t)),
                        None => format!("parameter {name}"),
                    },
                    ty_name: ty.as_ref().and_then(type_base_name),
                    scope_start: body.span,
                    scope_end: end,
                });
            }
            expr_locals(source, body, decls, out);
        }
        ExprKind::If(cond, then, els) => {
            expr_locals(source, cond, decls, out);
            block_locals(source, then, decls, out);
            block_locals(source, els, decls, out);
        }
        ExprKind::IfLet(segs, then, els) => {
            let_chain_locals(source, segs, "if-let binding", expr.span, then, decls, out);
            block_locals(source, then, decls, out);
            block_locals(source, els, decls, out);
        }
        ExprKind::Interp(segs) => {
            for seg in segs {
                if let InterpSeg::Expr(inner) = seg {
                    expr_locals(source, inner, decls, out);
                }
            }
        }
        ExprKind::Match(scrutinee, arms) => {
            expr_locals(source, scrutinee, decls, out);
            let scrut_ty = infer_expr_type(scrutinee, decls, out, scrutinee.span);
            for arm in arms {
                let (body_start, body_end) = match &arm.body {
                    ArmBody::Block(block) => (block.span, brace_end_span(source, block.span)),
                    ArmBody::Expr(e) => (e.span, expr_end_span(source, e.span)),
                };
                // Bindings scope over the guard as well as
                // the body (batch 15: hover in `if s.x > 0`
                // resolves `s`); the guard expression's own
                // span may start at its operator, so scope
                // from the arm start.
                push_pattern_locals(
                    source,
                    &arm.pattern,
                    scrut_ty.as_deref(),
                    decls,
                    "match binding",
                    arm.span,
                    body_start,
                    arm.span,
                    body_end,
                    out,
                );
                if let Some(guard) = &arm.guard {
                    expr_locals(source, guard, decls, out);
                }
                match &arm.body {
                    ArmBody::Block(block) => block_locals(source, block, decls, out),
                    ArmBody::Expr(e) => expr_locals(source, e, decls, out),
                }
            }
        }
        ExprKind::Block(block) | ExprKind::Defer(block) => block_locals(source, block, decls, out),
        ExprKind::Select(arms) => {
            for arm in arms {
                let arm_binding = match &arm.kind {
                    SelectArmKind::Recv { binding, channel } => {
                        expr_locals(source, channel, decls, out);
                        binding
                    }
                    SelectArmKind::Send {
                        binding,
                        channel,
                        value,
                    } => {
                        expr_locals(source, channel, decls, out);
                        expr_locals(source, value, decls, out);
                        binding
                    }
                    _ => &None,
                };
                {
                    if let Some(name) = arm_binding {
                        if name != "_" {
                            let name_span =
                                name_token_span(source, name, arm.span).unwrap_or(arm.span);
                            out.push(LocalInfo {
                                name: name.clone(),
                                name_span,
                                detail: format!("select binding {name}"),
                                ty_name: None,
                                scope_start: arm.body.span,
                                scope_end: brace_end_span(source, arm.body.span),
                            });
                        }
                    }
                }
                if let SelectArmKind::Timeout(e) = &arm.kind {
                    expr_locals(source, e, decls, out);
                }
                block_locals(source, &arm.body, decls, out);
            }
        }
        ExprKind::Guard { cond, els } => {
            expr_locals(source, cond, decls, out);
            block_locals(source, els, decls, out);
        }
        ExprKind::Yield(inner)
        | ExprKind::YieldFrom(inner)
        | ExprKind::DeferExpr(inner)
        | ExprKind::NamedArg(_, inner)
        | ExprKind::Spread(inner) => expr_locals(source, inner, decls, out),
        ExprKind::MacroCall(_, args) => {
            for arg in args {
                expr_locals(source, arg, decls, out);
            }
        }
        ExprKind::Int(_)
        | ExprKind::Float(_)
        | ExprKind::Num(_)
        | ExprKind::Str(_)
        | ExprKind::Bool(_)
        | ExprKind::Name(_)
        | ExprKind::Qualified(_) => {}
        ExprKind::SafeNav(inner, _, args) => {
            expr_locals(source, inner, decls, out);
            if let Some(args) = args {
                for a in args {
                    expr_locals(source, a, decls, out);
                }
            }
        }
        ExprKind::Coalesce(a, b) | ExprKind::Pipeline(a, b) => {
            expr_locals(source, a, decls, out);
            expr_locals(source, b, decls, out);
        }
        ExprKind::When(scrut, arms) => {
            expr_locals(source, scrut, decls, out);
            for arm in arms {
                if let ArmBody::Expr(e) = &arm.body {
                    expr_locals(source, e, decls, out);
                }
            }
        }
        ExprKind::SpreadList(items) => {
            for i in items {
                expr_locals(source, i, decls, out);
            }
        }
    }
}

/// The local binding of `name` visible at `pos`, if any: the
/// innermost (latest-starting) scope that contains the
/// position, or the binding whose declaration is at `pos`.
fn local_at(locals: &[LocalInfo], name: &str, pos: Span) -> Option<LocalInfo> {
    locals
        .iter()
        .filter(|l| {
            l.name == name
                && (l.name_span == pos
                    || (span_le(l.scope_start, pos) && span_le(pos, l.scope_end)))
        })
        .max_by(|a, b| {
            (a.scope_start.line, a.scope_start.col)
                .cmp(&(b.scope_start.line, b.scope_start.col))
                .then_with(|| {
                    (b.scope_end.line, b.scope_end.col).cmp(&(a.scope_end.line, a.scope_end.col))
                })
        })
        .cloned()
}

const BUILTIN_SIGS: &[(&str, &str)] = &[
    ("print", "fn print(value) -> Unit"),
    ("println", "fn println(value) -> Unit"),
    ("eprint", "fn eprint(value) -> Unit"),
    ("eprintln", "fn eprintln(value) -> Unit"),
    ("panic", "fn panic(message: String) -> Never"),
    ("read_file", "fn read_file(path: String) -> String"),
    (
        "write_file",
        "fn write_file(path: String, contents: String) -> Unit",
    ),
    (
        "append_file",
        "fn append_file(path: String, contents: String) -> Unit",
    ),
    ("file_exists", "fn file_exists(path: String) -> Bool"),
    ("remove_file", "fn remove_file(path: String) -> Unit"),
    ("input", "fn input() -> String"),
    ("env", "fn env(name: String) -> String"),
    ("time_ms", "fn time_ms() -> Int"),
    ("monotonic_ms", "fn monotonic_ms() -> Int"),
    ("sleep_ms", "fn sleep_ms(ms: Int) -> Unit"),
    ("arg", "fn arg(index: Int) -> String"),
    ("arg_count", "fn arg_count() -> Int"),
    ("exit", "fn exit(code: Int) -> Never"),
    ("to_string", "fn to_string(value) -> String"),
    ("debug_render", "fn debug_render(value) -> String"),
    ("char_string", "fn char_string(c: Char) -> String"),
    ("byte_string", "fn byte_string(b: Byte) -> String"),
    ("os_random", "fn os_random(count: Int) -> String"),
    ("float_bits", "fn float_bits(value: Float) -> Int"),
    ("float_from_bits", "fn float_from_bits(bits: Int) -> Float"),
    ("spawn", "fn spawn(task) -> Task"),
    ("channel", "fn channel() -> Channel"),
    ("cancel_token", "fn cancel_token() -> CancelToken"),
    ("udp_bind", "fn udp_bind(port: Int) -> Int"),
    (
        "udp_connect",
        "fn udp_connect(fd: Int, host: String, port: Int) -> Bool",
    ),
    ("udp_send", "fn udp_send(fd: Int, data: String) -> Bool"),
    (
        "udp_send_to",
        "fn udp_send_to(fd: Int, host: String, port: Int, data: String) -> Bool",
    ),
    ("udp_recv", "fn udp_recv(fd: Int) -> String"),
    ("udp_recv_from", "fn udp_recv_from(fd: Int) -> String"),
    ("udp_peer_host", "fn udp_peer_host(fd: Int) -> String"),
    ("udp_peer_port", "fn udp_peer_port(fd: Int) -> Int"),
    ("udp_close", "fn udp_close(fd: Int) -> Bool"),
    ("udp_local_port", "fn udp_local_port(fd: Int) -> Int"),
    (
        "tcp_set_timeout",
        "fn tcp_set_timeout(fd: Int, timeout_ms: Int) -> Bool",
    ),
    (
        "udp_set_timeout",
        "fn udp_set_timeout(fd: Int, timeout_ms: Int) -> Bool",
    ),
    (
        "rename_file",
        "fn rename_file(old_path: String, new_path: String) -> Bool",
    ),
    (
        "io_read_file",
        "fn io_read_file(path: String) -> Result<String, Int>",
    ),
    (
        "io_read_range",
        "fn io_read_range(path: String, offset: Int, length: Int) -> Result<String, Int>",
    ),
    (
        "io_write_file",
        "fn io_write_file(path: String, contents: String) -> Int",
    ),
    (
        "io_append_file",
        "fn io_append_file(path: String, contents: String) -> Int",
    ),
    (
        "io_copy_file",
        "fn io_copy_file(source: String, target: String) -> Int",
    ),
    (
        "io_rename",
        "fn io_rename(old_path: String, new_path: String) -> Int",
    ),
    ("io_remove", "fn io_remove(path: String) -> Int"),
    ("io_mkdir", "fn io_mkdir(path: String) -> Int"),
    ("io_rmdir", "fn io_rmdir(path: String) -> Int"),
    (
        "io_list_dir",
        "fn io_list_dir(path: String) -> Result<List<String>, Int>",
    ),
    (
        "io_stat",
        "fn io_stat(path: String, follow: Bool) -> List<Int>",
    ),
    (
        "io_statvfs",
        "fn io_statvfs(path: String) -> List<Int>",
    ),
    ("io_watch_open", "fn io_watch_open(path: String) -> Int"),
    (
        "io_watch_next",
        "fn io_watch_next(handle: Int, timeout_ms: Int) -> String",
    ),
    ("io_watch_close", "fn io_watch_close(handle: Int) -> Bool"),
    (
        "io_chmod",
        "fn io_chmod(path: String, mode: Int) -> Int",
    ),
    (
        "io_open_rw",
        "fn io_open_rw(path: String, create: Bool) -> Int",
    ),
    (
        "io_pread",
        "fn io_pread(fd: Int, offset: Int, length: Int) -> Result<String, Int>",
    ),
    (
        "io_pwrite",
        "fn io_pwrite(fd: Int, offset: Int, contents: String) -> Int",
    ),
    (
        "io_lock_range",
        "fn io_lock_range(fd: Int, offset: Int, length: Int, exclusive: Bool) -> Int",
    ),
    (
        "io_unlock_range",
        "fn io_unlock_range(fd: Int, offset: Int, length: Int) -> Int",
    ),
    (
        "io_close_fd",
        "fn io_close_fd(fd: Int) -> Int",
    ),
    (
        "io_fsync_fd",
        "fn io_fsync_fd(fd: Int) -> Int",
    ),
    (
        "io_ftruncate",
        "fn io_ftruncate(fd: Int, size: Int) -> Int",
    ),
    ("io_thread_id", "fn io_thread_id() -> Int"),
    (
        "proc_run",
        "fn proc_run(argv: List<String>, stdin: String, timeout_ms: Int, cwd: String, extra_env: List<String>) -> Result<List<String>, Int>",
    ),
    (
        "io_process_run",
        "fn io_process_run(program: String, args: List<String>, stdin_text: String, env_entries: List<String>, cwd: String, timeout_ms: Int, max_output: Int, flags: Int) -> Result<List<String>, Int>",
    ),
    ("fsync_file", "fn fsync_file(path: String) -> Bool"),
    ("fsync_dir", "fn fsync_dir(path: String) -> Bool"),
    (
        "list_dir",
        "fn list_dir(path: String) -> Result<List<String>, String>",
    ),
    ("is_dir", "fn is_dir(path: String) -> Bool"),
    ("is_symlink", "fn is_symlink(path: String) -> Bool"),
    ("make_dir", "fn make_dir(path: String) -> Bool"),
    ("remove_dir", "fn remove_dir(path: String) -> Bool"),
    ("file_try_lock", "fn file_try_lock(path: String) -> Int"),
    ("file_unlock", "fn file_unlock(handle: Int) -> Bool"),
    ("net_resolve", "fn net_resolve(host: String) -> String"),
    ("net_parse_ip", "fn net_parse_ip(host: String) -> String"),
    ("net_last_error", "fn net_last_error() -> Int"),
    (
        "net_error_string",
        "fn net_error_string(code: Int) -> String",
    ),
    ("net_hostname", "fn net_hostname() -> String"),
    (
        "tcp_connect_timeout",
        "fn tcp_connect_timeout(host: String, port: Int, timeout_ms: Int) -> Int",
    ),
    (
        "tcp_listen_addr",
        "fn tcp_listen_addr(host: String, port: Int) -> Int",
    ),
    ("tcp_listen6", "fn tcp_listen6(port: Int) -> Int"),
    (
        "tcp_accept_timeout",
        "fn tcp_accept_timeout(fd: Int, timeout_ms: Int) -> Int",
    ),
    ("tcp_peer_host", "fn tcp_peer_host(fd: Int) -> String"),
    ("tcp_peer_port", "fn tcp_peer_port(fd: Int) -> Int"),
    ("tcp_local_host", "fn tcp_local_host(fd: Int) -> String"),
    ("tcp_local_port", "fn tcp_local_port(fd: Int) -> Int"),
    (
        "tcp_recv_n",
        "fn tcp_recv_n(fd: Int, max_bytes: Int) -> String",
    ),
    ("tcp_shutdown", "fn tcp_shutdown(fd: Int, how: Int) -> Bool"),
    (
        "tcp_set_read_timeout",
        "fn tcp_set_read_timeout(fd: Int, timeout_ms: Int) -> Bool",
    ),
    (
        "tcp_set_write_timeout",
        "fn tcp_set_write_timeout(fd: Int, timeout_ms: Int) -> Bool",
    ),
    (
        "udp_set_read_timeout",
        "fn udp_set_read_timeout(fd: Int, timeout_ms: Int) -> Bool",
    ),
    (
        "udp_set_write_timeout",
        "fn udp_set_write_timeout(fd: Int, timeout_ms: Int) -> Bool",
    ),
    (
        "tcp_set_nodelay",
        "fn tcp_set_nodelay(fd: Int, on: Bool) -> Bool",
    ),
    ("tcp_get_nodelay", "fn tcp_get_nodelay(fd: Int) -> Int"),
    (
        "tcp_set_keepalive",
        "fn tcp_set_keepalive(fd: Int, on: Bool) -> Bool",
    ),
    ("tcp_get_keepalive", "fn tcp_get_keepalive(fd: Int) -> Int"),
    (
        "tcp_set_keepalive_params",
        "fn tcp_set_keepalive_params(fd: Int, idle_s: Int, interval_s: Int, count: Int) -> Bool",
    ),
    (
        "udp_bind_addr",
        "fn udp_bind_addr(host: String, port: Int) -> Int",
    ),
    ("udp_bind6", "fn udp_bind6(port: Int) -> Int"),
    (
        "udp_bind_reuse_addr",
        "fn udp_bind_reuse_addr(host: String, port: Int) -> Int",
    ),
    ("udp_local_host", "fn udp_local_host(fd: Int) -> String"),
    ("udp_disconnect", "fn udp_disconnect(fd: Int) -> Bool"),
    ("udp_peek", "fn udp_peek(fd: Int) -> String"),
    (
        "udp_set_broadcast",
        "fn udp_set_broadcast(fd: Int, on: Bool) -> Bool",
    ),
    ("udp_get_broadcast", "fn udp_get_broadcast(fd: Int) -> Int"),
    ("udp_set_ttl", "fn udp_set_ttl(fd: Int, ttl: Int) -> Bool"),
    ("udp_set_ecn", "fn udp_set_ecn(fd: Int, tos: Int) -> Bool"),
    ("udp_get_ecn", "fn udp_get_ecn(fd: Int) -> Int"),
    ("udp_set_recv_ecn", "fn udp_set_recv_ecn(fd: Int, enable: Bool) -> Bool"),
    ("udp_recv_from_ecn", "fn udp_recv_from_ecn(fd: Int) -> String"),
    ("udp_last_recv_ecn", "fn udp_last_recv_ecn() -> Int"),
    ("udp_get_ttl", "fn udp_get_ttl(fd: Int) -> Int"),
    (
        "udp_set_multicast_ttl",
        "fn udp_set_multicast_ttl(fd: Int, ttl: Int) -> Bool",
    ),
    (
        "udp_set_multicast_loop",
        "fn udp_set_multicast_loop(fd: Int, on: Bool) -> Bool",
    ),
    (
        "udp_join_multicast",
        "fn udp_join_multicast(fd: Int, group: String) -> Bool",
    ),
    (
        "udp_leave_multicast",
        "fn udp_leave_multicast(fd: Int, group: String) -> Bool",
    ),
    (
        "sock_set_recv_buffer",
        "fn sock_set_recv_buffer(fd: Int, bytes: Int) -> Bool",
    ),
    (
        "sock_set_send_buffer",
        "fn sock_set_send_buffer(fd: Int, bytes: Int) -> Bool",
    ),
    (
        "sock_get_recv_buffer",
        "fn sock_get_recv_buffer(fd: Int) -> Int",
    ),
    (
        "sock_get_send_buffer",
        "fn sock_get_send_buffer(fd: Int) -> Int",
    ),
    (
        "sock_set_reuseaddr",
        "fn sock_set_reuseaddr(fd: Int, on: Bool) -> Bool",
    ),
    (
        "sock_get_reuseaddr",
        "fn sock_get_reuseaddr(fd: Int) -> Int",
    ),
    ("net_clear_error", "fn net_clear_error() -> Int"),
    ("net_idna_to_ascii", "fn net_idna_to_ascii(host: String) -> String"),
        ("net_dnssec_last_status", "fn net_dnssec_last_status() -> Int"),
    ("net_search_domains", "fn net_search_domains() -> String"),
    ("tcp_connect_happy", "fn tcp_connect_happy(host: String, port: Int, timeout_ms: Int, delay_ms: Int) -> Int"),
    ("tcp_connect_start", "fn tcp_connect_start(host: String, port: Int) -> Int"),
    ("sock_connect_result", "fn sock_connect_result(fd: Int) -> Int"),
    ("tcp_connect_deadline", "fn tcp_connect_deadline(host: String, port: Int, deadline_ms: Int) -> Int"),
    ("tcp_accept_deadline", "fn tcp_accept_deadline(fd: Int, deadline_ms: Int) -> Int"),
    ("sock_poll", "fn sock_poll(fd: Int, events: Int, timeout_ms: Int) -> Int"),
    ("sock_poll_cancel", "fn sock_poll_cancel(fd: Int, events: Int, cancel_fd: Int, timeout_ms: Int) -> Int"),
    ("net_cancel_new", "fn net_cancel_new() -> Int"),
    ("net_cancel_signal", "fn net_cancel_signal(fd: Int) -> Bool"),
    ("sock_set_nonblocking", "fn sock_set_nonblocking(fd: Int, on: Bool) -> Bool"),
    ("sock_get_nonblocking", "fn sock_get_nonblocking(fd: Int) -> Int"),
    ("sock_set_read_deadline", "fn sock_set_read_deadline(fd: Int, deadline_ms: Int) -> Bool"),
    ("sock_set_write_deadline", "fn sock_set_write_deadline(fd: Int, deadline_ms: Int) -> Bool"),
    ("udp_shutdown", "fn udp_shutdown(fd: Int, how: Int) -> Bool"),
    ("udp_recv_trunc", "fn udp_recv_trunc(fd: Int, max_bytes: Int) -> String"),
    ("udp_last_datagram_len", "fn udp_last_datagram_len() -> Int"),
    ("tcp_send_parts", "fn tcp_send_parts(fd: Int, parts: List<String>) -> Int"),
    ("udp_send_parts", "fn udp_send_parts(fd: Int, parts: List<String>) -> Bool"),
    ("udp_send_batch", "fn udp_send_batch(fd: Int, datagrams: List<String>) -> Int"),
    ("udp_recv_batch", "fn udp_recv_batch(fd: Int, count: Int, max_bytes: Int) -> String"),
    ("sock_set_reuseport", "fn sock_set_reuseport(fd: Int, on: Bool) -> Bool"),
    ("sock_get_reuseport", "fn sock_get_reuseport(fd: Int) -> Int"),
    ("sock_set_v6only", "fn sock_set_v6only(fd: Int, on: Bool) -> Bool"),
    ("sock_get_v6only", "fn sock_get_v6only(fd: Int) -> Int"),
    ("sock_set_linger", "fn sock_set_linger(fd: Int, on: Bool, seconds: Int) -> Bool"),
    ("sock_get_linger", "fn sock_get_linger(fd: Int) -> Int"),
    ("tcp_info", "fn tcp_info(fd: Int) -> String"),
    ("tcp_set_quickack", "fn tcp_set_quickack(fd: Int, on: Bool) -> Bool"),
    ("tcp_get_quickack", "fn tcp_get_quickack(fd: Int) -> Int"),
    ("tcp_set_cork", "fn tcp_set_cork(fd: Int, on: Bool) -> Bool"),
    ("udp_join_multicast_if", "fn udp_join_multicast_if(fd: Int, group: String, iface: String) -> Bool"),
    ("udp_leave_multicast_if", "fn udp_leave_multicast_if(fd: Int, group: String, iface: String) -> Bool"),
    ("udp_join_source_multicast", "fn udp_join_source_multicast(fd: Int, group: String, source: String, iface: String) -> Bool"),
    ("udp_leave_source_multicast", "fn udp_leave_source_multicast(fd: Int, group: String, source: String, iface: String) -> Bool"),
    ("udp_set_multicast_if", "fn udp_set_multicast_if(fd: Int, iface: String) -> Bool"),
    ("udp_join_multicast6", "fn udp_join_multicast6(fd: Int, group: String, ifindex: Int) -> Bool"),
    ("udp_leave_multicast6", "fn udp_leave_multicast6(fd: Int, group: String, ifindex: Int) -> Bool"),
    ("sock_family", "fn sock_family(fd: Int) -> Int"),
    ("net_nss_hosts", "fn net_nss_hosts() -> String"),
    (
        "net_sort_addresses",
        "fn net_sort_addresses(addresses: String) -> String",
    ),
    (
        "net_connect_errors",
        "fn net_connect_errors() -> String",
    ),
    (
        "sock_open",
        "fn sock_open(family: Int, kind: Int) -> Int",
    ),
    (
        "sock_bind",
        "fn sock_bind(fd: Int, host: String, port: Int) -> Bool",
    ),
    (
        "sock_listen",
        "fn sock_listen(fd: Int, backlog: Int) -> Bool",
    ),
    (
        "sock_connect",
        "fn sock_connect(fd: Int, host: String, port: Int) -> Bool",
    ),
    (
        "udp_recv_batch_from",
        "fn udp_recv_batch_from(fd: Int, count: Int, max_bytes: Int) -> String",
    ),
];

fn builtin_sig(name: &str) -> Option<&'static str> {
    BUILTIN_SIGS
        .iter()
        .find(|(n, _)| *n == name)
        .map(|(_, sig)| *sig)
}

/// Builtin methods per builtin type (mirrors the checker's
/// cannot-redefine lists), for member completion and hover.
fn builtin_methods(type_name: &str) -> &'static [&'static str] {
    match type_name {
        "String" => &[
            "len",
            "byte_at",
            "slice",
            "contains",
            "starts_with",
            "ends_with",
            "trim",
            "upper",
            "lower",
            "repeat",
            "is_empty",
        ],
        "List" => &[
            "push",
            "pop",
            "get",
            "remove",
            "insert",
            "clear",
            "resize",
            "copy",
            "fill_range",
            "contains",
            "is_empty",
            "len",
        ],
        "Task" => &["join"],
        "Channel" => &[
            "send",
            "try_send",
            "recv",
            "try_recv",
            "send_cancellable",
            "recv_cancellable",
            "close",
            "is_closed",
            "len",
            "capacity",
        ],
        "Generator" => &["next", "take", "collect", "close", "is_closed"],
        "CancelToken" => &["cancel", "is_cancelled"],
        "Int" | "Int8" | "Int16" | "Int32" | "Byte" | "UInt16" | "UInt32" | "UInt64" | "Int128"
        | "UInt128" | "Float" | "Float16" | "Float32" | "Char" => &[
            "abs",
            "min",
            "max",
            "checked_add",
            "checked_sub",
            "checked_mul",
            "checked_div",
            "checked_rem",
            "checked_neg",
            "saturating_add",
            "saturating_sub",
            "saturating_mul",
            "wrapping_add",
            "wrapping_sub",
            "wrapping_mul",
            "wrapping_neg",
            "is_nan",
            "is_finite",
            "is_infinite",
            "to_string",
        ],
        _ => &[],
    }
}

const BUILTIN_TYPES: &[&str] = &[
    "Int",
    "Int64",
    "Int8",
    "Int16",
    "Int32",
    "Byte",
    "UInt8",
    "UInt16",
    "UInt32",
    "UInt64",
    "Int128",
    "UInt128",
    "Float",
    "Float64",
    "Float32",
    "Float16",
    "Char",
    "Bool",
    "String",
    "Unit",
    "Option",
    "Result",
    "List",
    "Task",
    "Channel",
    "Never",
    "Generator",
    "CancelToken",
    "Self",
];

/// What a name at a position resolved to.
#[derive(Clone, Debug)]
struct Resolved {
    name: String,
    detail: String,
    kind: u32,
    /// Declaration name span, in `target_source` coordinates.
    name_span: Span,
    /// `None` = current document; `Some(uri)` = imported file.
    uri: Option<String>,
    target_source: Option<String>,
    params: Vec<(String, String)>,
    container: Option<String>,
    ty_name: Option<String>,
    is_top: bool,
    is_local: bool,
    is_builtin: bool,
    local: Option<LocalInfo>,
}

impl Resolved {
    fn from_decl(decl: DeclInfo) -> Resolved {
        Resolved {
            name: decl.name,
            detail: decl.detail,
            kind: decl.kind,
            name_span: decl.name_span,
            uri: None,
            target_source: None,
            params: decl.params,
            container: decl.container,
            ty_name: decl.ty_name,
            is_top: decl.is_top,
            is_local: false,
            is_builtin: false,
            local: None,
        }
    }
}

/// Inferred types of call arguments between the parens at
/// token indices `open`..`close`, for generic inference
/// from a call receiver. Single-token arguments (a
/// local/top-level name or a literal) and struct-literal
/// / call arguments are typed; anything richer stays
/// unknown here -- the AST path (`infer_expr_type`)
/// covers let-bound receivers.
fn token_arg_types(
    toks: &[crate::lexer::Token],
    open: usize,
    close: usize,
    pos: Span,
    decls: &[DeclInfo],
    locals: &[LocalInfo],
) -> Vec<Option<String>> {
    if close <= open + 1 {
        return Vec::new();
    }
    let mut groups: Vec<(usize, usize)> = Vec::new();
    let mut start = open + 1;
    let mut depth = 0i32;
    for (i, tok) in toks.iter().enumerate().take(close).skip(open + 1) {
        match tok.tok {
            Tok::LParen | Tok::LBracket | Tok::LBrace | Tok::Lt => depth += 1,
            Tok::RParen | Tok::RBracket | Tok::RBrace | Tok::Gt => depth -= 1,
            Tok::Comma if depth == 0 => {
                groups.push((start, i));
                start = i + 1;
            }
            _ => {}
        }
    }
    groups.push((start, close));
    groups
        .iter()
        .map(|(from, to)| {
            if to - from != 1 {
                // Struct-literal and call arguments type
                // through the fallback initializer model
                // (batch 14: `make_box(Point { ... })`
                // binds T=Point mid-typing, including
                // when make_box is imported). Anything
                // richer stays unknown.
                let second = toks.get(from + 1).map(|t| &t.tok);
                if matches!(&toks[*from].tok, Tok::Ident(_))
                    && matches!(second, Some(Tok::LBrace) | Some(Tok::LParen))
                {
                    return fallback_initializer_type(toks, *from, decls, locals);
                }
                return None;
            }
            match &toks[*from].tok {
                Tok::Ident(name) => {
                    local_at(locals, name, pos)
                        .and_then(|l| l.ty_name)
                        .or_else(|| {
                            decls
                                .iter()
                                .find(|d| d.is_top && &d.name == name)
                                .and_then(|d| d.ty_name.clone())
                        })
                }
                Tok::Int(_) => Some("Int".to_string()),
                Tok::Float(_) => Some("Float".to_string()),
                Tok::Str(_) => Some("String".to_string()),
                Tok::True | Tok::False => Some("Bool".to_string()),
                _ => None,
            }
        })
        .collect()
}

/// Full type of the receiver expression ending just before
/// the dot token at `dot_idx`: identifier chains (`p`,
/// `p.inner`, `self`), call receivers (`make_point().x`,
/// `p.shift().x`), and index receivers (`points[0].x`).
/// Locals carry inferred initializer types, so
/// `let p = make_point(); p.x` resolves too.
fn receiver_type_full(
    source: &str,
    toks: &[crate::lexer::Token],
    dot_idx: usize,
    pos: Span,
    decls: &[DeclInfo],
    locals: &[LocalInfo],
) -> Option<String> {
    if dot_idx == 0 {
        return None;
    }
    match &toks[dot_idx - 1].tok {
        Tok::Ident(_) => {
            let mut chain: Vec<String> = Vec::new();
            let mut i = dot_idx;
            while let Tok::Ident(name) = &toks[i - 1].tok {
                chain.push(name.clone());
                if i >= 3 && toks[i - 2].tok == Tok::Dot {
                    i -= 2;
                } else {
                    break;
                }
            }
            chain.reverse();
            let head = chain.first()?;
            let mut ty = if head == "self" {
                enclosing_type(source, pos)
            } else {
                local_at(locals, head, pos)
                    .and_then(|l| l.ty_name)
                    .or_else(|| {
                        decls
                            .iter()
                            .find(|d| d.is_top && &d.name == head)
                            .and_then(|d| d.ty_name.clone())
                    })
            }?;
            for field in &chain[1..] {
                let member = member_decl_in(source, decls, &base_type_name(&ty), field)?;
                ty = member_type_substituted(decls, &ty, &member)?;
            }
            Some(ty)
        }
        Tok::RParen => {
            let mut depth = 0i32;
            let mut open = None;
            let mut i = dot_idx - 1;
            loop {
                match toks[i].tok {
                    Tok::RParen => depth += 1,
                    Tok::LParen => {
                        depth -= 1;
                        if depth == 0 {
                            open = Some(i);
                            break;
                        }
                    }
                    _ => {}
                }
                if i == 0 {
                    break;
                }
                i -= 1;
            }
            let open = open?;
            if open == 0 {
                return None;
            }
            // Generic call receiver: `wrap<Point>(p).x` --
            // the callee sits before `<...>(...)`.
            let mut callee_at = open - 1;
            let mut explicit: Option<Vec<String>> = None;
            if toks[callee_at].tok == Tok::Gt {
                let mut depth = 0i32;
                let mut lt = None;
                let mut j = callee_at;
                loop {
                    match toks[j].tok {
                        Tok::Gt => depth += 1,
                        Tok::Lt => {
                            depth -= 1;
                            if depth == 0 {
                                lt = Some(j);
                                break;
                            }
                        }
                        _ => {}
                    }
                    if j == 0 {
                        break;
                    }
                    j -= 1;
                }
                let lt = lt?;
                if lt == 0 {
                    return None;
                }
                let mut args: Vec<String> = Vec::new();
                let mut cur = String::new();
                let mut inner_depth = 0i32;
                for tok in &toks[lt + 1..callee_at] {
                    match &tok.tok {
                        Tok::Ident(name) => cur.push_str(name),
                        Tok::Lt => {
                            inner_depth += 1;
                            cur.push('<');
                        }
                        Tok::Gt => {
                            inner_depth -= 1;
                            cur.push('>');
                        }
                        Tok::Comma if inner_depth == 0 => {
                            args.push(cur.trim().to_string());
                            cur = String::new();
                        }
                        Tok::Comma => cur.push_str(", "),
                        _ => {}
                    }
                }
                if !cur.trim().is_empty() {
                    args.push(cur.trim().to_string());
                }
                explicit = Some(args);
                callee_at = lt - 1;
            }
            let callee = match &toks[callee_at].tok {
                Tok::Ident(name) => name.clone(),
                _ => return None,
            };
            // Argument types for generic inference, from
            // single-token arguments (a local, a literal).
            let arg_types = token_arg_types(toks, open, dot_idx - 1, pos, decls, locals);
            if callee_at >= 2 && toks[callee_at - 1].tok == Tok::Dot {
                let recv = receiver_type_full(source, toks, callee_at - 1, pos, decls, locals)?;
                let member = member_decl_in(source, decls, &base_type_name(&recv), &callee)?;
                let map = receiver_type_map(decls, &recv);
                let mut method_decl = member.clone();
                method_decl.ty_name = member.ty_name.as_ref().map(|ty| substitute_type(ty, &map));
                method_decl.params = member
                    .params
                    .iter()
                    .map(|(n, ty)| (n.clone(), substitute_type(ty, &map)))
                    .collect();
                return generic_call_return(&method_decl, explicit.as_deref(), &arg_types);
            }
            if callee_at >= 2 && toks[callee_at - 1].tok == Tok::ColonColon {
                if let Tok::Ident(owner) = &toks[callee_at - 2].tok {
                    if owner == "Option" && callee == "Some" {
                        return None;
                    }
                    return member_decl_in(source, decls, owner, &callee)
                        .and_then(|d| d.ty_name)
                        .or_else(|| Some(owner.clone()));
                }
                return None;
            }
            decls
                .iter()
                .find(|d| d.is_top && d.name == callee)
                .and_then(|d| generic_call_return(d, explicit.as_deref(), &arg_types))
                .or_else(|| {
                    decls
                        .iter()
                        .find(|d| d.is_top && d.name == callee && matches!(d.kind, 23 | 5))
                        .map(|d| d.name.clone())
                })
        }
        Tok::RBracket => {
            let mut depth = 0i32;
            let mut open = None;
            let mut i = dot_idx - 1;
            loop {
                match toks[i].tok {
                    Tok::RBracket => depth += 1,
                    Tok::LBracket => {
                        depth -= 1;
                        if depth == 0 {
                            open = Some(i);
                            break;
                        }
                    }
                    _ => {}
                }
                if i == 0 {
                    break;
                }
                i -= 1;
            }
            let open = open?;
            if open == 0 {
                return None;
            }
            let recv = receiver_type_full(source, toks, open, pos, decls, locals)?;
            element_type(&recv)
        }
        _ => None,
    }
}

/// Member of `type_name` (following class `extends` chains),
/// preferring a field/property over a method of the same name.
fn member_decl(decls: &[DeclInfo], type_name: &str, name: &str) -> Option<DeclInfo> {
    let mut current = Some(type_name.to_string());
    let mut hops = 0;
    while let Some(ty) = current {
        hops += 1;
        if hops > 16 {
            break;
        }
        let candidates: Vec<&DeclInfo> = decls
            .iter()
            .filter(|d| !d.is_top && d.container.as_deref() == Some(ty.as_str()) && d.name == name)
            .collect();
        if let Some(found) = candidates
            .iter()
            .find(|d| d.kind == 8 || d.kind == 7)
            .or_else(|| candidates.first())
        {
            return Some((*found).clone());
        }
        current = class_parent(decls, &ty);
    }
    None
}

fn class_parent(_decls: &[DeclInfo], _type_name: &str) -> Option<String> {
    // Parent links live in the AST, not DeclInfo; the caller
    // that needs inheritance passes through `member_decl_in`.
    None
}

fn member_decl_in(
    source: &str,
    decls: &[DeclInfo],
    type_name: &str,
    name: &str,
) -> Option<DeclInfo> {
    if let Some(found) = member_decl(decls, type_name, name) {
        return Some(found);
    }
    // Walk `extends` ancestors from the AST.
    let prog = parse_doc(source)?;
    let mut current = type_name.to_string();
    for _ in 0..16 {
        let parent = prog.items.iter().find_map(|item| match item {
            Item::Class(c) if c.name == current => c.parent.as_ref().map(|(p, _)| p.clone()),
            _ => None,
        })?;
        if let Some(found) = member_decl(decls, &parent, name) {
            return Some(found);
        }
        current = parent;
    }
    None
}

/// Type whose impl/class body contains `pos` (for `self`).
fn enclosing_type(source: &str, pos: Span) -> Option<String> {
    let prog = parse_doc(source)?;
    for item in &prog.items {
        match item {
            Item::Impl(im) => {
                let end = brace_end_span(source, im.span);
                if span_le(im.span, pos) && span_le(pos, end) {
                    return Some(im.type_name.clone());
                }
            }
            Item::Class(c) => {
                let end = brace_end_span(source, c.span);
                if span_le(c.span, pos) && span_le(pos, end) {
                    return Some(c.name.clone());
                }
            }
            _ => {}
        }
    }
    None
}

/// Direct imports of a document: (written path, span).
fn imports_of(source: &str) -> Vec<(String, Span)> {
    match parse_doc(source) {
        Some(prog) => prog
            .items
            .iter()
            .filter_map(|item| match item {
                Item::Import(path, span, _, _) => Some((path.clone(), *span)),
                _ => None,
            })
            .collect(),
        // Mid-typing files may not parse yet (batch 14):
        // `import "path";` is still recognisable from
        // tokens, so cross-file inference keeps working
        // while the user types a member access.
        None => {
            let toks = tokens_of(source);
            let mut out = Vec::new();
            for pair in toks.windows(2) {
                if pair[0].tok == Tok::Import {
                    if let Tok::Str(path) = &pair[1].tok {
                        out.push((path.clone(), pair[0].span));
                    }
                }
            }
            out
        }
    }
}

/// Resolve the word at an LSP position to its declaration.
/// `docs` maps open-document URIs to their buffer text, so an
/// imported file that is open resolves against the buffer.
fn resolve_at(
    source: &str,
    uri: &str,
    docs: &std::collections::HashMap<String, String>,
    line: usize,
    character: usize,
) -> Option<(String, Pos, Pos, Resolved)> {
    let (word, start, end) = word_range_at(source, line, character)?;
    // `get`/`set` are contextual (property accessors) and also
    // ordinary method names, so they still resolve.
    if KEYWORDS.contains(&word.as_str()) && word != "get" && word != "set" {
        return None;
    }
    let line_text = source.lines().nth(line).unwrap_or("");
    let char_col = char_index_at_utf16(line_text, start.1) + 1;
    let pos = Span::new(line + 1, char_col);
    let toks = tokens_of(source);
    let tok_idx = toks.iter().position(|t| t.span == pos);
    let prev = tok_idx.and_then(|i| if i > 0 { Some(&toks[i - 1].tok) } else { None });
    let decls = all_decls(source);
    // Cross-file inference (batch 14): receiver and
    // initializer types resolve against imported
    // declarations too. Declaration identity below
    // still uses only the local `decls`.
    let inference = decls_with_imports(source, uri, docs);
    let locals = collect_locals_with(source, &inference);

    let resolved = if let Some(decl) = decls.iter().find(|d| d.name_span == pos && d.name == word) {
        // Cursor on the declaration name itself (including
        // methods/fields/variants, which are not top-level).
        Some(Resolved::from_decl(decl.clone()))
    } else if prev == Some(&Tok::Dot) {
        let dot_idx = tok_idx.unwrap() - 1;
        match receiver_type_full(source, &toks, dot_idx, pos, &inference, &locals) {
            Some(full_ty) => match member_decl_in(source, &decls, &base_type_name(&full_ty), &word)
            {
                Some(decl) => {
                    // Hover shows the substituted type:
                    // `Box<Point>.value` is `value: Point`,
                    // not `value: T` (closure batch 11).
                    let mut resolved = Resolved::from_decl(decl.clone());
                    let map = receiver_type_map(&inference, &full_ty);
                    if !map.is_empty() {
                        resolved.detail = substitute_type(&resolved.detail, &map);
                        resolved.ty_name = member_type_substituted(&inference, &full_ty, &decl);
                        resolved.params = resolved
                            .params
                            .iter()
                            .map(|(n, ty)| (n.clone(), substitute_type(ty, &map)))
                            .collect();
                    }
                    Some(resolved)
                }
                None if builtin_methods(&base_type_name(&full_ty)).contains(&word.as_str()) => {
                    let ty = base_type_name(&full_ty);
                    Some(Resolved {
                        name: word.clone(),
                        detail: format!("fn {ty}::{word}(...)  (builtin method)"),
                        kind: 6,
                        name_span: pos,
                        uri: None,
                        target_source: None,
                        params: Vec::new(),
                        container: Some(ty),
                        ty_name: None,
                        is_top: false,
                        is_local: false,
                        is_builtin: true,
                        local: None,
                    })
                }
                None => {
                    // Member of an imported type (batch 13):
                    // the receiver type is known but its
                    // declaration lives in an imported file,
                    // so hover/definition/references/rename
                    // resolve there instead of failing.
                    // Batch 14: hover detail substitutes
                    // the receiver's type arguments too
                    // (`Box<Point>.value` from an import
                    // shows `value: Point`, not `value: T`).
                    imported_member(source, uri, docs, &base_type_name(&full_ty), &word).map(
                        |mut resolved| {
                            let map = receiver_type_map(&inference, &full_ty);
                            if !map.is_empty() {
                                resolved.detail = substitute_type(&resolved.detail, &map);
                                if let Some(ty) = &resolved.ty_name {
                                    resolved.ty_name = Some(substitute_type(ty, &map));
                                }
                                resolved.params = resolved
                                    .params
                                    .iter()
                                    .map(|(n, ty)| (n.clone(), substitute_type(ty, &map)))
                                    .collect();
                            }
                            resolved
                        },
                    )
                }
            },
            None => {
                // Unknown receiver: only a unique member name
                // in the file is safe to jump to.
                let candidates: Vec<&DeclInfo> = decls
                    .iter()
                    .filter(|d| !d.is_top && d.name == word)
                    .collect();
                if candidates.len() == 1 {
                    Some(Resolved::from_decl(candidates[0].clone()))
                } else {
                    None
                }
            }
        }
    } else if prev == Some(&Tok::ColonColon) {
        let owner = tok_idx
            .and_then(|i| if i >= 2 { Some(&toks[i - 2].tok) } else { None })
            .and_then(|t| match t {
                Tok::Ident(name) => Some(name.clone()),
                _ => None,
            });
        match owner {
            Some(owner) => match member_decl_in(source, &decls, &owner, &word) {
                Some(decl) => Some(Resolved::from_decl(decl)),
                None if (owner == "Option" && (word == "Some" || word == "None"))
                    || (owner == "Result" && (word == "Ok" || word == "Err")) =>
                {
                    Some(Resolved {
                        name: word.clone(),
                        detail: format!("{owner}::{word}  (builtin variant)"),
                        kind: 22,
                        name_span: pos,
                        uri: None,
                        target_source: None,
                        params: Vec::new(),
                        container: Some(owner),
                        ty_name: None,
                        is_top: false,
                        is_local: false,
                        is_builtin: true,
                        local: None,
                    })
                }
                None => {
                    // Associated function of an imported type:
                    // fall through to the import search by
                    // member name in imported files.
                    imported_member(source, uri, docs, &owner, &word)
                }
            },
            None => None,
        }
    } else if let Some(local) = local_at(&locals, &word, pos) {
        Some(Resolved {
            name: word.clone(),
            detail: local.detail.clone(),
            kind: 13,
            name_span: local.name_span,
            uri: None,
            target_source: None,
            params: Vec::new(),
            container: None,
            ty_name: local.ty_name.clone(),
            is_top: false,
            is_local: true,
            is_builtin: false,
            local: Some(local),
        })
    } else if let Some(decl) = decls.iter().find(|d| d.is_top && d.name == word) {
        Some(Resolved::from_decl(decl.clone()))
    } else if let Some(found) = imported_decl(source, uri, docs, &word) {
        Some(found)
    } else if BUILTINS.contains(&word.as_str()) {
        Some(Resolved {
            name: word.clone(),
            detail: builtin_sig(&word)
                .map(|s| s.to_string())
                .unwrap_or_else(|| format!("fn {word}(...)  (YEV builtin)")),
            kind: 12,
            name_span: pos,
            uri: None,
            target_source: None,
            params: Vec::new(),
            container: None,
            ty_name: None,
            is_top: false,
            is_local: false,
            is_builtin: true,
            local: None,
        })
    } else if BUILTIN_TYPES.contains(&word.as_str()) {
        Some(Resolved {
            name: word.clone(),
            detail: format!("builtin type {word}"),
            kind: 5,
            name_span: pos,
            uri: None,
            target_source: None,
            params: Vec::new(),
            container: None,
            ty_name: Some(word.clone()),
            is_top: false,
            is_local: false,
            is_builtin: true,
            local: None,
        })
    } else {
        None
    }?;
    Some((word, start, end, resolved))
}

/// Read an imported file: the open buffer when the editor has
/// it open, otherwise the disk copy. Returns (uri, text).
fn read_import(
    doc_uri: &str,
    docs: &std::collections::HashMap<String, String>,
    written: &str,
) -> Option<(String, String)> {
    if written.starts_with("pkg:") || written.contains("://") {
        return None;
    }
    let doc_path = uri_to_path(doc_uri);
    let dir = std::path::Path::new(&doc_path).parent()?;
    let joined = dir.join(written);
    // Prefer an open buffer for the same file.
    for (open_uri, text) in docs {
        let open_path = uri_to_path(open_uri);
        if std::path::Path::new(&open_path) == joined
            || std::fs::canonicalize(&open_path).ok() == std::fs::canonicalize(&joined).ok()
                && std::fs::canonicalize(&joined).is_ok()
        {
            return Some((open_uri.clone(), text.clone()));
        }
    }
    let text = std::fs::read_to_string(&joined).ok()?;
    let canonical = std::fs::canonicalize(&joined).unwrap_or(joined);
    Some((path_to_uri(&canonical.to_string_lossy()), text))
}

fn imported_decl(
    source: &str,
    uri: &str,
    docs: &std::collections::HashMap<String, String>,
    word: &str,
) -> Option<Resolved> {
    for (written, _) in imports_of(source) {
        if let Some((file_uri, text)) = read_import(uri, docs, &written) {
            if let Some(decl) = all_decls(&text)
                .into_iter()
                .find(|d| d.is_top && d.name == word)
            {
                let mut resolved = Resolved::from_decl(decl);
                resolved.detail = format!("{}\n// from {written}", resolved.detail);
                resolved.uri = Some(file_uri);
                resolved.target_source = Some(text);
                return Some(resolved);
            }
        }
    }
    None
}

fn imported_member(
    source: &str,
    uri: &str,
    docs: &std::collections::HashMap<String, String>,
    owner: &str,
    word: &str,
) -> Option<Resolved> {
    for (written, _) in imports_of(source) {
        if let Some((file_uri, text)) = read_import(uri, docs, &written) {
            let decls = all_decls(&text);
            if let Some(decl) = member_decl_in(&text, &decls, owner, word) {
                let mut resolved = Resolved::from_decl(decl);
                resolved.detail = format!("{}\n// from {written}", resolved.detail);
                resolved.uri = Some(file_uri);
                resolved.target_source = Some(text);
                return Some(resolved);
            }
        }
    }
    None
}

/// Declarations for type inference in `source`: its own
/// declarations first, then imported declarations
/// (transitively, since an imported function's return
/// type may be declared in that file's own import).
/// Closure batch 14, closing the batch-11/13 remainder
/// "inference is intra-file". A top-level name already
/// declared closer to `source` shadows the same name
/// further away, and a shadowed type's members are not
/// merged. Import cycles and runaway graphs are cut by
/// a visited set and a file cap. These declarations
/// carry spans in their own files, so they are for
/// inference only -- declaration identity, definition
/// targets and rename spans still resolve through the
/// local/imported paths, never through this list.
fn decls_with_imports(
    source: &str,
    uri: &str,
    docs: &std::collections::HashMap<String, String>,
) -> Vec<DeclInfo> {
    fn visit(
        source: &str,
        uri: &str,
        docs: &std::collections::HashMap<String, String>,
        out: &mut Vec<DeclInfo>,
        seen_top: &mut Vec<String>,
        visited: &mut Vec<String>,
    ) {
        if visited.len() >= 64 {
            return;
        }
        let path = uri_to_path(uri);
        if visited.contains(&path) {
            return;
        }
        visited.push(path);
        let decls = all_decls(source);
        let mut added_top: Vec<String> = Vec::new();
        for decl in decls.iter().filter(|d| d.is_top) {
            if !seen_top.contains(&decl.name) {
                seen_top.push(decl.name.clone());
                added_top.push(decl.name.clone());
                out.push(decl.clone());
            }
        }
        for decl in decls.iter().filter(|d| !d.is_top) {
            let container = decl.container.clone().unwrap_or_default();
            // Members of a type added from this file, or
            // of a type not declared anywhere yet (an
            // impl for an imported type), merge; members
            // of a shadowed type do not.
            if added_top.contains(&container) || !seen_top.contains(&container) {
                out.push(decl.clone());
            }
        }
        for (written, _) in imports_of(source) {
            if let Some((file_uri, text)) = read_import(uri, docs, &written) {
                visit(&text, &file_uri, docs, out, seen_top, visited);
            }
        }
    }
    let mut out = Vec::new();
    let mut seen_top = Vec::new();
    let mut visited = Vec::new();
    visit(source, uri, docs, &mut out, &mut seen_top, &mut visited);
    out
}

/// Doc comment lines (`//` / `///`) immediately above a
/// declaration, as markdown text.
fn doc_comment(source: &str, decl_span: Span) -> String {
    let lines: Vec<&str> = source.lines().collect();
    let mut idx = decl_span.line.saturating_sub(1);
    let mut collected: Vec<String> = Vec::new();
    while idx > 0 {
        let prev = lines[idx - 1].trim();
        if let Some(rest) = prev.strip_prefix("///").or_else(|| prev.strip_prefix("//")) {
            collected.push(rest.trim().to_string());
            idx -= 1;
        } else {
            break;
        }
    }
    collected.reverse();
    collected.join("\n")
}

// ---- completion / signature help / folding / links / inlay /
// code actions / workspace scan (wave 8) ----

/// Is the cursor inside a string or comment? Scans the source
/// up to the cursor with the same literal rules as the lexer.
fn cursor_in_string_or_comment(source: &str, offset: usize) -> bool {
    let chars: Vec<char> = source[..offset.min(source.len())].chars().collect();
    let mut i = 0usize;
    while i < chars.len() {
        let c = chars[i];
        if c == '/' && chars.get(i + 1) == Some(&'/') {
            // Line comment: inside only if no newline since.
            let mut j = i;
            while j < chars.len() && chars[j] != '\n' {
                j += 1;
            }
            if j == chars.len() {
                return true;
            }
            i = j;
        } else if c == '/' && chars.get(i + 1) == Some(&'*') {
            // Closure53-a: block comments nest.
            let mut j = i;
            let mut comment_depth = 0usize;
            let mut closed = false;
            while j + 1 < chars.len() {
                if chars[j] == '/' && chars[j + 1] == '*' {
                    comment_depth += 1;
                    j += 2;
                } else if chars[j] == '*' && chars[j + 1] == '/' {
                    comment_depth -= 1;
                    j += 2;
                    if comment_depth == 0 {
                        closed = true;
                        break;
                    }
                } else {
                    j += 1;
                }
            }
            if !closed {
                return true;
            }
            i = j;
        } else if c == '"' || (c == 'f' && chars.get(i + 1) == Some(&'"')) {
            if c == 'f' {
                i += 1;
            }
            i += 1; // opening quote
            let mut closed = false;
            while i < chars.len() {
                match chars[i] {
                    '\\' => i += 2,
                    '"' => {
                        closed = true;
                        i += 1;
                        break;
                    }
                    '\n' => break,
                    _ => i += 1,
                }
            }
            if !closed {
                return true;
            }
        } else if c == '\'' {
            // Char literal (a lifetime-like `'` does not exist
            // in YEV); skip to the closing quote on this line.
            let mut j = i + 1;
            let mut closed = false;
            while j < chars.len() && chars[j] != '\n' {
                if chars[j] == '\\' {
                    j += 2;
                    continue;
                }
                if chars[j] == '\'' {
                    closed = true;
                    j += 1;
                    break;
                }
                j += 1;
            }
            if closed {
                i = j;
            } else {
                i += 1;
            }
        } else {
            i += 1;
        }
    }
    false
}

fn completion_item(label: &str, kind: u32, detail: &str, sort: &str) -> String {
    format!(
        "{{\"label\":\"{}\",\"kind\":{kind},\"detail\":\"{}\",\"sortText\":\"{sort}{}\"}}",
        json_escape(label),
        json_escape(detail),
        json_escape(label)
    )
}

/// CompletionItemKind for a SymbolKind.
fn completion_kind(symbol_kind: u32) -> u32 {
    match symbol_kind {
        6 => 2,   // Method
        12 => 3,  // Function
        8 => 5,   // Field
        7 => 10,  // Property
        5 => 7,   // Class
        11 => 8,  // Interface
        10 => 13, // Enum
        22 => 20, // EnumMember
        14 => 21, // Constant
        23 => 22, // Struct
        _ => 6,   // Variable
    }
}

/// Context-aware completion items (JSON array body).
fn completion_items(
    source: &str,
    uri: &str,
    docs: &std::collections::HashMap<String, String>,
    line: usize,
    character: usize,
) -> Vec<String> {
    let offset = offset_at(source, line, character);
    let before = &source[..offset.min(source.len())];
    // Import path completion: `import "hel|` -> sibling .yev files.
    let line_start = before.rfind('\n').map(|i| i + 1).unwrap_or(0);
    let line_before = &before[line_start..];
    if let Some(rest) = line_before.trim_start().strip_prefix("import") {
        if let Some(quote) = rest.find('"') {
            let partial = &rest[quote + 1..];
            if !partial.contains('"') {
                let doc_path = uri_to_path(uri);
                if let Some(dir) = std::path::Path::new(&doc_path).parent() {
                    let mut items = Vec::new();
                    if let Ok(entries) = std::fs::read_dir(dir) {
                        let mut names: Vec<String> = entries
                            .filter_map(|e| e.ok())
                            .map(|e| e.file_name().to_string_lossy().to_string())
                            .filter(|n| n.ends_with(".yev") && n.starts_with(partial))
                            .collect();
                        names.sort();
                        for name in names {
                            items.push(completion_item(&name, 17, "YEV module file", "0"));
                        }
                    }
                    return items;
                }
            }
        }
    }
    if cursor_in_string_or_comment(source, offset) {
        return Vec::new();
    }
    // Cross-file inference (batch 14): imported types,
    // members and functions complete like local ones.
    let local_decls = all_decls(source);
    let decls = decls_with_imports(source, uri, docs);
    let locals = collect_locals_with(source, &decls);
    let pos = Span::new(
        line + 1,
        char_index_at_utf16(source.lines().nth(line).unwrap_or(""), character) + 1,
    );
    let trimmed = before.trim_end();
    // Member completion after `.` (but not `..` ranges).
    if trimmed.ends_with('.') && !trimmed.ends_with("..") {
        let receiver: String = trimmed[..trimmed.len() - 1]
            .chars()
            .rev()
            .take_while(|c| c.is_alphanumeric() || *c == '_' || *c == '.')
            .collect::<String>()
            .chars()
            .rev()
            .collect();
        let mut items: Vec<String> = Vec::new();
        let mut seen: Vec<String> = Vec::new();
        let ty = {
            // Reuse receiver_type by locating the dot token.
            let toks = tokens_of(source);
            let dot_idx = toks
                .iter()
                .rposition(|t| t.tok == Tok::Dot && span_le(t.span, pos));
            dot_idx.and_then(|i| receiver_type_full(source, &toks, i, pos, &decls, &locals))
        };
        let _ = receiver;
        match ty {
            Some(full_ty) => {
                let ty = base_type_name(&full_ty);
                // Members of the type and its ancestors.
                let mut types = vec![ty.clone()];
                if let Some(prog) = parse_doc(source) {
                    let mut current = ty.clone();
                    for _ in 0..16 {
                        let parent = prog.items.iter().find_map(|item| match item {
                            Item::Class(c) if c.name == current => {
                                c.parent.as_ref().map(|(p, _)| p.clone())
                            }
                            _ => None,
                        });
                        match parent {
                            Some(p) => {
                                types.push(p.clone());
                                current = p;
                            }
                            None => break,
                        }
                    }
                }
                for decl in decls.iter().filter(|d| {
                    !d.is_top && d.container.as_ref().is_some_and(|c| types.contains(c))
                }) {
                    if !seen.contains(&decl.name) {
                        seen.push(decl.name.clone());
                        // Detail with the receiver's type
                        // arguments substituted.
                        let detail =
                            substitute_type(&decl.detail, &receiver_type_map(&decls, &full_ty));
                        items.push(completion_item(
                            &decl.name,
                            completion_kind(decl.kind),
                            &detail,
                            "0",
                        ));
                    }
                }
                for method in builtin_methods(&ty) {
                    if !seen.contains(&method.to_string()) {
                        items.push(completion_item(
                            method,
                            2,
                            &format!("builtin method of {ty}"),
                            "1",
                        ));
                    }
                }
            }
            None => {
                // Unknown receiver type: every member in the
                // file, deduplicated, rather than keywords.
                // Local only, so an import of a large unit
                // does not flood the list (batch 14).
                for decl in local_decls.iter().filter(|d| !d.is_top) {
                    if !seen.contains(&decl.name) {
                        seen.push(decl.name.clone());
                        items.push(completion_item(
                            &decl.name,
                            completion_kind(decl.kind),
                            &decl.detail,
                            "0",
                        ));
                    }
                }
            }
        }
        return items;
    }
    // Associated completion after `Type::`.
    if trimmed.ends_with("::") {
        let owner: String = trimmed
            .strip_suffix("::")
            .unwrap_or(trimmed)
            .chars()
            .rev()
            .take_while(|c| c.is_alphanumeric() || *c == '_')
            .collect::<String>()
            .chars()
            .rev()
            .collect();
        let mut items = Vec::new();
        for decl in decls
            .iter()
            .filter(|d| !d.is_top && d.container.as_deref() == Some(owner.as_str()))
        {
            items.push(completion_item(
                &decl.name,
                completion_kind(decl.kind),
                &decl.detail,
                "0",
            ));
        }
        if owner == "Option" {
            items.push(completion_item("Some", 20, "Option::Some(value)", "0"));
            items.push(completion_item("None", 20, "Option::None", "0"));
        }
        if owner == "Result" {
            items.push(completion_item("Ok", 20, "Result::Ok(value)", "0"));
            items.push(completion_item("Err", 20, "Result::Err(error)", "0"));
        }
        return items;
    }
    // General completion: locals in scope first, then top-level
    // declarations, builtins and keywords. A local shadows a
    // top-level name of the same label.
    let mut items: Vec<String> = Vec::new();
    let mut seen: Vec<String> = Vec::new();
    let mut in_scope: Vec<&LocalInfo> = locals
        .iter()
        .filter(|l| span_le(l.scope_start, pos) && span_le(pos, l.scope_end))
        .collect();
    in_scope.sort_by(|a, b| {
        (b.scope_start.line, b.scope_start.col).cmp(&(a.scope_start.line, a.scope_start.col))
    });
    for local in in_scope {
        if !seen.contains(&local.name) {
            seen.push(local.name.clone());
            items.push(completion_item(&local.name, 6, &local.detail, "0"));
        }
    }
    for decl in decls.iter().filter(|d| d.is_top) {
        if !seen.contains(&decl.name) {
            seen.push(decl.name.clone());
            items.push(completion_item(
                &decl.name,
                completion_kind(decl.kind),
                &decl.detail,
                "1",
            ));
        }
    }
    for builtin in BUILTINS {
        if !seen.contains(&builtin.to_string()) {
            items.push(completion_item(
                builtin,
                3,
                builtin_sig(builtin).unwrap_or("YEV builtin"),
                "2",
            ));
        }
    }
    for ty in BUILTIN_TYPES {
        if *ty != "Self" && !seen.contains(&ty.to_string()) {
            items.push(completion_item(ty, 7, "builtin type", "2"));
        }
    }
    for kw in KEYWORDS {
        items.push(completion_item(kw, 14, "keyword", "3"));
    }
    items
}

/// Signature help at a position: the innermost unclosed call,
/// its callee signature and the active parameter index.
fn signature_help(
    source: &str,
    uri: &str,
    docs: &std::collections::HashMap<String, String>,
    line: usize,
    character: usize,
) -> Option<String> {
    let offset = offset_at(source, line, character);
    if cursor_in_string_or_comment(source, offset) {
        return None;
    }
    let pos = Span::new(
        line + 1,
        char_index_at_utf16(source.lines().nth(line).unwrap_or(""), character) + 1,
    );
    let toks = tokens_of(source);
    // Token stack of open brackets before the cursor.
    let mut stack: Vec<usize> = Vec::new();
    for (i, t) in toks.iter().enumerate() {
        if !span_le(t.span, pos) || t.span == pos {
            break;
        }
        match t.tok {
            Tok::LParen | Tok::LBracket | Tok::LBrace => stack.push(i),
            Tok::RParen | Tok::RBracket | Tok::RBrace => {
                stack.pop();
            }
            _ => {}
        }
    }
    // Innermost open paren that is a call (preceded by a name).
    let mut call: Option<(usize, String, usize)> = None; // (paren idx, callee, active param)
    for &open_idx in stack.iter().rev() {
        if toks[open_idx].tok != Tok::LParen || open_idx == 0 {
            continue;
        }
        let callee = match &toks[open_idx - 1].tok {
            Tok::Ident(name) => name.clone(),
            _ => continue,
        };
        // Active parameter: top-level commas since the paren.
        let mut depth = 0i64;
        let mut commas = 0usize;
        for t in &toks[open_idx + 1..] {
            if !span_le(t.span, pos) || t.span == pos {
                break;
            }
            match t.tok {
                Tok::LParen | Tok::LBracket | Tok::LBrace => depth += 1,
                Tok::RParen | Tok::RBracket | Tok::RBrace => depth -= 1,
                Tok::Comma if depth == 0 => commas += 1,
                _ => {}
            }
        }
        call = Some((open_idx, callee, commas));
        break;
    }
    let (open_idx, callee, active) = call?;
    // Resolve the callee at its own position.
    let callee_span = toks[open_idx - 1].span;
    let callee_line = callee_span.line - 1;
    let callee_col = utf16_col(
        source.lines().nth(callee_line).unwrap_or(""),
        callee_span.col,
    );
    let (label, params): (String, Vec<(String, String)>) =
        match resolve_at(source, uri, docs, callee_line, callee_col) {
            Some((_, _, _, resolved)) if !resolved.params.is_empty() || !resolved.is_builtin => {
                (resolved.detail.clone(), resolved.params.clone())
            }
            _ => {
                {
                    let sig = builtin_sig(&callee)?;
                    // Parse "fn name(a: T, b) -> R" parameter names.
                    let inner = sig
                        .split('(')
                        .nth(1)
                        .and_then(|rest| rest.split(')').next())
                        .unwrap_or("");
                    let params = inner
                        .split(',')
                        .map(|p| p.trim())
                        .filter(|p| !p.is_empty())
                        .map(|p| match p.split_once(':') {
                            Some((n, t)) => (n.trim().to_string(), t.trim().to_string()),
                            None => (p.to_string(), String::new()),
                        })
                        .collect();
                    (sig.to_string(), params)
                }
            }
        };
    // Skip the implicit self parameter in the active index.
    let display_params: Vec<&(String, String)> =
        params.iter().filter(|(n, _)| n != "self").collect();
    let active = if display_params.is_empty() {
        0
    } else {
        active.min(display_params.len() - 1)
    };
    let param_json = display_params
        .iter()
        .map(|(n, t)| {
            let label = if t.is_empty() {
                n.clone()
            } else {
                format!("{n}: {t}")
            };
            format!("{{\"label\":\"{}\"}}", json_escape(&label))
        })
        .collect::<Vec<_>>()
        .join(",");
    Some(format!(
        "{{\"signatures\":[{{\"label\":\"{}\",\"parameters\":[{param_json}]}}],\"activeSignature\":0,\"activeParameter\":{active}}}",
        json_escape(&label)
    ))
}

/// Folding ranges for brace blocks and consecutive comment
/// lines. The closing-brace line stays visible (endLine is
/// the line before it), as editors expect.
fn folding_ranges(source: &str) -> Vec<String> {
    let toks = tokens_of(source);
    let mut out: Vec<String> = Vec::new();
    let mut stack: Vec<Span> = Vec::new();
    for t in &toks {
        match t.tok {
            Tok::LBrace => stack.push(t.span),
            Tok::RBrace => {
                if let Some(open) = stack.pop() {
                    let start_line = open.line - 1;
                    let close_line = t.span.line - 1;
                    if close_line > start_line + 1 {
                        let end_line = close_line - 1;
                        let end_text = source.lines().nth(end_line).unwrap_or("");
                        out.push(format!(
                            "{{\"startLine\":{start_line},\"startCharacter\":{},\"endLine\":{end_line},\"endCharacter\":{},\"kind\":\"region\"}}",
                            utf16_col(source.lines().nth(start_line).unwrap_or(""), open.col),
                            end_text.chars().map(|c| c.len_utf16()).sum::<usize>()
                        ));
                    }
                }
            }
            _ => {}
        }
    }
    // Consecutive // comment lines (3+).
    let lines: Vec<&str> = source.lines().collect();
    let mut run_start: Option<usize> = None;
    for (i, text) in lines.iter().enumerate() {
        if text.trim_start().starts_with("//") {
            if run_start.is_none() {
                run_start = Some(i);
            }
        } else {
            if let Some(start) = run_start.take() {
                if i - start >= 3 {
                    out.push(format!(
                        "{{\"startLine\":{start},\"startCharacter\":0,\"endLine\":{},\"endCharacter\":{},\"kind\":\"comment\"}}",
                        i - 1,
                        lines[i - 1].chars().map(|c| c.len_utf16()).sum::<usize>()
                    ));
                }
            }
        }
    }
    if let Some(start) = run_start {
        if lines.len() - start >= 3 {
            out.push(format!(
                "{{\"startLine\":{start},\"startCharacter\":0,\"endLine\":{},\"endCharacter\":{},\"kind\":\"comment\"}}",
                lines.len() - 1,
                lines[lines.len() - 1]
                    .chars()
                    .map(|c| c.len_utf16())
                    .sum::<usize>()
            ));
        }
    }
    out
}

/// Document links for `import "file.yev";` statements.
fn document_links(
    source: &str,
    uri: &str,
    docs: &std::collections::HashMap<String, String>,
) -> Vec<String> {
    let mut out = Vec::new();
    for (written, span) in imports_of(source) {
        let Some((target_uri, _)) = read_import(uri, docs, &written) else {
            continue;
        };
        // Range of the quoted path on the import line.
        let line = span.line - 1;
        let text = source.lines().nth(line).unwrap_or("");
        let Some(quote_byte) = text.find('"') else {
            continue;
        };
        let start_col = text[..quote_byte]
            .chars()
            .map(|c| c.len_utf16())
            .sum::<usize>();
        let width = written.chars().map(|c| c.len_utf16()).sum::<usize>() + 2;
        out.push(format!(
            "{{\"range\":{},\"target\":\"{}\",\"tooltip\":\"{}\"}}",
            range_json((line, start_col), (line, start_col + width)),
            json_escape(&target_uri),
            json_escape(&written)
        ));
    }
    out
}

/// Inlay hints: parameter names at call sites of known
/// functions, and inferred types for `let`/`var` without an
/// annotation when the initializer type is obvious.
fn inlay_hints(
    source: &str,
    uri: &str,
    docs: &std::collections::HashMap<String, String>,
    range: Option<(usize, usize)>,
) -> Vec<String> {
    let Some(prog) = parse_doc(source) else {
        return Vec::new();
    };
    // Cross-file inference (batch 14): inferred-type
    // and parameter-name hints cover imported
    // functions and types.
    let decls = decls_with_imports(source, uri, docs);
    let mut out: Vec<String> = Vec::new();
    let in_range = |line0: usize| match range {
        Some((lo, hi)) => line0 >= lo && line0 <= hi,
        None => true,
    };
    fn walk_block(
        source: &str,
        block: &Block,
        decls: &[DeclInfo],
        in_range: &dyn Fn(usize) -> bool,
        out: &mut Vec<String>,
    ) {
        for stmt in &block.stmts {
            if let Stmt::Let {
                name,
                span,
                ty: None,
                value,
                ..
            } = stmt
            {
                if let Some(inferred) =
                    infer_expr_type(value, decls, &collect_locals_with(source, decls), *span)
                {
                    if let Some(name_span) = name_token_span(source, name, *span) {
                        let line0 = name_span.line - 1;
                        if in_range(line0) {
                            let (_, col) = span_end_pos(source, name_span, name);
                            out.push(format!(
                                "{{\"position\":{},\"label\":\": {}\",\"kind\":1,\"paddingLeft\":false}}",
                                pos_json((line0, col)),
                                json_escape(&inferred)
                            ));
                        }
                    }
                }
            }
            walk_stmt(source, stmt, decls, in_range, out);
        }
        if let Some(tail) = &block.tail {
            walk_expr(source, tail, decls, in_range, out);
        }
    }
    fn walk_stmt(
        source: &str,
        stmt: &Stmt,
        decls: &[DeclInfo],
        in_range: &dyn Fn(usize) -> bool,
        out: &mut Vec<String>,
    ) {
        match stmt {
            Stmt::Let { value, .. } | Stmt::LetTuple { value, .. } => {
                walk_expr(source, value, decls, in_range, out)
            }
            Stmt::Assign { place, value, .. } => {
                walk_expr(source, place, decls, in_range, out);
                walk_expr(source, value, decls, in_range, out);
            }
            Stmt::Return(value, _) => {
                if let Some(value) = value {
                    walk_expr(source, value, decls, in_range, out);
                }
            }
            Stmt::If {
                cond, then, els, ..
            } => {
                walk_expr(source, cond, decls, in_range, out);
                walk_block(source, then, decls, in_range, out);
                if let Some(boxed) = els {
                    match &**boxed {
                        StmtOrBlock::Block(b) => walk_block(source, b, decls, in_range, out),
                        StmtOrBlock::If(inner) => walk_stmt(source, inner, decls, in_range, out),
                    }
                }
            }
            Stmt::While { cond, body, .. } => {
                walk_expr(source, cond, decls, in_range, out);
                walk_block(source, body, decls, in_range, out);
            }
            Stmt::For { from, to, body, .. } => {
                walk_expr(source, from, decls, in_range, out);
                walk_expr(source, to, decls, in_range, out);
                walk_block(source, body, decls, in_range, out);
            }
            Stmt::ForEach { iter, body, .. } => {
                walk_expr(source, iter, decls, in_range, out);
                walk_block(source, body, decls, in_range, out);
            }
            Stmt::Expr(expr) => walk_expr(source, expr, decls, in_range, out),
            Stmt::Break(_, _) | Stmt::Continue(_, _) => {}
            Stmt::GuardLet { value, els, .. } => {
                walk_expr(source, value, decls, in_range, out);
                for s in &els.stmts {
                    walk_stmt(source, s, decls, in_range, out);
                }
            }
            Stmt::IfLet {
                segs, then, els, ..
            } => {
                for seg in segs {
                    match seg {
                        LetChainSeg::Pattern(_, scrut, _) => {
                            walk_expr(source, scrut, decls, in_range, out)
                        }
                        LetChainSeg::Cond(cond) => walk_expr(source, cond, decls, in_range, out),
                    }
                }
                walk_block(source, then, decls, in_range, out);
                if let Some(boxed) = els {
                    match &**boxed {
                        StmtOrBlock::Block(b) => walk_block(source, b, decls, in_range, out),
                        StmtOrBlock::If(inner) => walk_stmt(source, inner, decls, in_range, out),
                    }
                }
            }
            Stmt::WhileLet { segs, body, .. } => {
                for seg in segs {
                    match seg {
                        LetChainSeg::Pattern(_, scrut, _) => {
                            walk_expr(source, scrut, decls, in_range, out)
                        }
                        LetChainSeg::Cond(cond) => walk_expr(source, cond, decls, in_range, out),
                    }
                }
                walk_block(source, body, decls, in_range, out);
            }
            Stmt::LetPattern { value, els, .. } => {
                walk_expr(source, value, decls, in_range, out);
                if let Some(els) = els {
                    walk_block(source, els, decls, in_range, out);
                }
            }
            Stmt::LocalFn(decl) => {
                for s in &decl.body.stmts {
                    walk_stmt(source, s, decls, in_range, out);
                }
            }
        }
    }
    fn walk_expr(
        source: &str,
        expr: &Expr,
        decls: &[DeclInfo],
        in_range: &dyn Fn(usize) -> bool,
        out: &mut Vec<String>,
    ) {
        match &expr.kind {
            ExprKind::Call(callee, args) => {
                if let ExprKind::Name(name) = &callee.kind {
                    if let Some(decl) = decls.iter().find(|d| d.is_top && &d.name == name) {
                        for (arg, (param, _)) in args.iter().zip(decl.params.iter()) {
                            // No hint when the argument already
                            // is the parameter name.
                            if matches!(&arg.kind, ExprKind::Name(n) if n == param) {
                                continue;
                            }
                            let line0 = arg.span.line - 1;
                            if in_range(line0) {
                                let position = span_pos(source, arg.span);
                                out.push(format!(
                                    "{{\"position\":{},\"label\":\"{}:\",\"kind\":2,\"paddingRight\":true}}",
                                    pos_json(position),
                                    json_escape(param)
                                ));
                            }
                        }
                    }
                }
                walk_expr(source, callee, decls, in_range, out);
                for arg in args {
                    walk_expr(source, arg, decls, in_range, out);
                }
            }
            ExprKind::Unary(_, inner)
            | ExprKind::Field(inner, _)
            | ExprKind::Try(inner)
            | ExprKind::Await(inner)
            | ExprKind::Yield(inner) => walk_expr(source, inner, decls, in_range, out),
            ExprKind::Binary(_, a, b) | ExprKind::Index(a, b) => {
                walk_expr(source, a, decls, in_range, out);
                walk_expr(source, b, decls, in_range, out);
            }
            ExprKind::GenericCall(_, _, args) => {
                for arg in args {
                    walk_expr(source, arg, decls, in_range, out);
                }
            }
            ExprKind::StructLit(_, fields) => {
                for (_, value, _) in fields {
                    walk_expr(source, value, decls, in_range, out);
                }
            }
            ExprKind::ListLit(items) | ExprKind::TupleLit(items) => {
                for item in items {
                    walk_expr(source, item, decls, in_range, out);
                }
            }
            ExprKind::Lambda { body, .. } | ExprKind::AsyncLambda { body, .. } => {
                walk_expr(source, body, decls, in_range, out)
            }
            ExprKind::If(cond, then, els) => {
                walk_expr(source, cond, decls, in_range, out);
                walk_block(source, then, decls, in_range, out);
                walk_block(source, els, decls, in_range, out);
            }
            ExprKind::Match(scrutinee, arms) => {
                walk_expr(source, scrutinee, decls, in_range, out);
                for arm in arms {
                    if let Some(guard) = &arm.guard {
                        walk_expr(source, guard, decls, in_range, out);
                    }
                    match &arm.body {
                        ArmBody::Block(block) => walk_block(source, block, decls, in_range, out),
                        ArmBody::Expr(e) => walk_expr(source, e, decls, in_range, out),
                    }
                }
            }
            ExprKind::Block(block) | ExprKind::Defer(block) => {
                walk_block(source, block, decls, in_range, out)
            }
            ExprKind::Select(arms) => {
                for arm in arms {
                    walk_block(source, &arm.body, decls, in_range, out);
                }
            }
            ExprKind::Guard { cond, els } => {
                walk_expr(source, cond, decls, in_range, out);
                walk_block(source, els, decls, in_range, out);
            }
            _ => {}
        }
    }
    for item in &prog.items {
        match item {
            Item::Fn(f) => walk_block(source, &f.body, &decls, &in_range, &mut out),
            Item::Impl(im) => {
                for m in &im.methods {
                    walk_block(source, &m.body, &decls, &in_range, &mut out);
                }
            }
            Item::Class(c) => {
                for method in &c.methods {
                    walk_block(source, &method.decl.body, &decls, &in_range, &mut out);
                }
            }
            _ => {}
        }
    }
    out
}

/// Levenshtein distance, for unknown-name quick fixes.
fn edit_distance(a: &str, b: &str) -> usize {
    let a: Vec<char> = a.chars().collect();
    let b: Vec<char> = b.chars().collect();
    let mut prev: Vec<usize> = (0..=b.len()).collect();
    for i in 1..=a.len() {
        let mut cur = vec![i];
        for j in 1..=b.len() {
            let cost = if a[i - 1] == b[j - 1] { 0 } else { 1 };
            cur.push((prev[j] + 1).min(cur[j - 1] + 1).min(prev[j - 1] + cost));
        }
        prev = cur;
    }
    prev[b.len()]
}

/// Code actions: format-all, plus a quick fix renaming an
/// unknown name (diagnostic E101) to the closest known name.
fn code_actions(
    source: &str,
    uri: &str,
    context_diags: &[Json],
    only: Option<&[Json]>,
) -> Vec<String> {
    let wants = |kind: &str| match only {
        None => true,
        Some(kinds) => kinds
            .iter()
            .filter_map(|k| k.as_str())
            .any(|k| kind == k || kind.starts_with(&format!("{k}."))),
    };
    let mut out: Vec<String> = Vec::new();
    if wants("source.formatAll") {
        if let Some(prog) = parse_doc_fmt(source, uri) {
            let formatted = crate::fmt::format_program_with_source(&prog, source);
            let formatted = with_doc_newline(&formatted, source);
            if formatted != source {
                let end = doc_end_pos(source);
                out.push(format!(
                    "{{\"title\":\"Format document\",\"kind\":\"source.formatAll\",\"edit\":{{\"changes\":{{\"{}\":[{{\"range\":{},\"newText\":\"{}\"}}]}}}}}}",
                    json_escape(uri),
                    range_json((0, 0), end),
                    json_escape(&formatted)
                ));
            }
        }
    }
    if wants("quickfix") {
        let decls = all_decls(source);
        let locals = collect_locals(source);
        let mut known: Vec<String> = decls.iter().map(|d| d.name.clone()).collect();
        known.extend(locals.iter().map(|l| l.name.clone()));
        known.extend(BUILTINS.iter().map(|b| b.to_string()));
        known.sort();
        known.dedup();
        for diag in context_diags {
            let message = diag.get("message").and_then(|m| m.as_str()).unwrap_or("");
            // "unknown name `x`" / "unknown function `x`" / ...
            let Some(unknown) = message
                .split('`')
                .nth(1)
                .filter(|_| message.starts_with("unknown"))
            else {
                continue;
            };
            let range = diag.get("range");
            let (Some(start), Some(end)) = (
                range.and_then(|r| r.get("start")),
                range.and_then(|r| r.get("end")),
            ) else {
                continue;
            };
            let (Some(sl), Some(sc), Some(el), Some(ec)) = (
                start.get("line").and_then(|v| v.as_usize()),
                start.get("character").and_then(|v| v.as_usize()),
                end.get("line").and_then(|v| v.as_usize()),
                end.get("character").and_then(|v| v.as_usize()),
            ) else {
                continue;
            };
            let mut candidates: Vec<(usize, &String)> = known
                .iter()
                .map(|k| (edit_distance(unknown, k), k))
                .filter(|(d, k)| *d <= 2 && k.as_str() != unknown)
                .collect();
            candidates.sort();
            for (_, candidate) in candidates.into_iter().take(3) {
                out.push(format!(
                    "{{\"title\":\"Change `{}` to `{}`\",\"kind\":\"quickfix\",\"diagnostics\":[{}],\"edit\":{{\"changes\":{{\"{}\":[{{\"range\":{},\"newText\":\"{}\"}}]}}}}}}",
                    json_escape(unknown),
                    json_escape(candidate),
                    diag.to_compact(),
                    json_escape(uri),
                    range_json((sl, sc), (el, ec)),
                    json_escape(candidate)
                ));
            }
        }
    }
    out
}

fn doc_end_pos(source: &str) -> Pos {
    if source.ends_with('\n') || source.is_empty() {
        (source.matches('\n').count(), 0)
    } else {
        let last = source.lines().last().unwrap_or("");
        (
            source.lines().count() - 1,
            last.chars().map(|c| c.len_utf16()).sum(),
        )
    }
}

/// Range formatting edits: format the whole document, diff
/// old vs new lines (LCS), and return only the edits whose
/// old lines intersect the requested line range (inclusive).
/// Lines outside the selection are never rewritten, even
/// when the formatter would change them: a hunk with as
/// many new lines as old (the common reindent/respace
/// case) is split per line so only selected lines are
/// edited (closure22 stage 9). A hunk that changes the
/// line count cannot be split safely, so it is returned
/// whole when it intersects the selection. Pure deletions
/// remove the lines' newlines too (no blank line is left
/// behind), and pure insertions carry their trailing
/// newline.
fn range_format_edits(
    source: &str,
    formatted: &str,
    start_line: usize,
    end_line: usize,
) -> Vec<(Pos, Pos, String)> {
    if source == formatted {
        return Vec::new();
    }
    let old: Vec<&str> = source.lines().collect();
    let new: Vec<&str> = formatted.lines().collect();
    let end_line = end_line.max(start_line);
    // Hunks: (old_start, old_end_exclusive, new_lines).
    let mut hunks: Vec<(usize, usize, Vec<String>)> = Vec::new();
    if old.len() > 4000 || new.len() > 4000 {
        // Cap the quadratic LCS table: trim the common
        // prefix/suffix and treat the middle as one hunk
        // (still split per line below when counts match).
        let mut prefix = 0;
        while prefix < old.len() && prefix < new.len() && old[prefix] == new[prefix] {
            prefix += 1;
        }
        let mut suffix = 0;
        while suffix < old.len() - prefix
            && suffix < new.len() - prefix
            && old[old.len() - 1 - suffix] == new[new.len() - 1 - suffix]
        {
            suffix += 1;
        }
        hunks.push((
            prefix,
            old.len() - suffix,
            new[prefix..new.len() - suffix]
                .iter()
                .map(|l| l.to_string())
                .collect(),
        ));
    } else {
        let mut lcs = vec![vec![0usize; new.len() + 1]; old.len() + 1];
        for i in (0..old.len()).rev() {
            for j in (0..new.len()).rev() {
                lcs[i][j] = if old[i] == new[j] {
                    lcs[i + 1][j + 1] + 1
                } else {
                    lcs[i + 1][j].max(lcs[i][j + 1])
                };
            }
        }
        // Walk the diff, grouping consecutive delete+insert
        // runs into hunks.
        let (mut i, mut j) = (0usize, 0usize);
        while i < old.len() || j < new.len() {
            if i < old.len() && j < new.len() && old[i] == new[j] {
                i += 1;
                j += 1;
                continue;
            }
            let hunk_old_start = i;
            let mut inserted: Vec<String> = Vec::new();
            while i < old.len() || j < new.len() {
                if i < old.len() && j < new.len() && old[i] == new[j] {
                    break;
                }
                if j < new.len() && (i >= old.len() || lcs[i][j + 1] >= lcs[i + 1][j]) {
                    inserted.push(new[j].to_string());
                    j += 1;
                } else if i < old.len() {
                    i += 1;
                }
            }
            hunks.push((hunk_old_start, i, inserted));
        }
    }
    let utf16_len = |line: &str| line.chars().map(|c| c.len_utf16()).sum::<usize>();
    let mut edits = Vec::new();
    for (hunk_start, hunk_end, inserted) in hunks {
        // Pure insertions at a line boundary belong to the
        // selection when the boundary line is inside it.
        let intersects = if hunk_start == hunk_end {
            hunk_start >= start_line && hunk_start <= end_line + 1
        } else {
            hunk_start <= end_line && hunk_end > start_line
        };
        if !intersects {
            continue;
        }
        if hunk_end - hunk_start == inserted.len() && hunk_end > hunk_start {
            // Same line count: edit only the selected
            // lines of the hunk, one edit per line.
            for (offset, text) in inserted.iter().enumerate() {
                let line = hunk_start + offset;
                if line < start_line || line > end_line || old[line] == text.as_str() {
                    continue;
                }
                edits.push(((line, 0), (line, utf16_len(old[line])), text.clone()));
            }
            continue;
        }
        if inserted.is_empty() {
            // Pure deletion: remove the newlines with the
            // lines, so no blank line remains. Deleting to
            // end of file needs the source to end with a
            // newline for the end position to exist;
            // otherwise delete the line contents and the
            // preceding newline via the previous line end.
            if hunk_end < old.len() || source.ends_with('\n') {
                edits.push(((hunk_start, 0), (hunk_end, 0), String::new()));
            } else if hunk_start > 0 {
                edits.push((
                    (hunk_start - 1, utf16_len(old[hunk_start - 1])),
                    (hunk_end - 1, utf16_len(old[hunk_end - 1])),
                    String::new(),
                ));
            } else {
                edits.push((
                    (0, 0),
                    (hunk_end - 1, utf16_len(old[hunk_end - 1])),
                    String::new(),
                ));
            }
            continue;
        }
        if hunk_start == hunk_end {
            // Pure insertion before `hunk_start` (which may
            // be one past the last line, at end of file).
            let mut text = inserted.join("\n");
            if hunk_start >= old.len() && !source.ends_with('\n') && !source.is_empty() {
                text = format!("\n{text}\n");
                edits.push((
                    (old.len() - 1, utf16_len(old[old.len() - 1])),
                    (old.len() - 1, utf16_len(old[old.len() - 1])),
                    text,
                ));
            } else {
                text.push('\n');
                edits.push(((hunk_start, 0), (hunk_start, 0), text));
            }
            continue;
        }
        // Line-count-changing replacement: whole hunk.
        let last = hunk_end - 1;
        edits.push((
            (hunk_start, 0),
            (last, utf16_len(old[last])),
            inserted.join("\n"),
        ));
    }
    edits
}

/// Selection ranges: word -> line -> enclosing brace block
/// -> whole document, as a nested parent chain.
fn selection_range_json(source: &str, line: usize, character: usize) -> String {
    let lines: Vec<&str> = source.lines().collect();
    let line_text = lines.get(line).cloned().unwrap_or("");
    let char_idx = char_index_at_utf16(line_text, character);
    let chars: Vec<char> = line_text.chars().collect();
    let mut word_start = char_idx.min(chars.len());
    while word_start > 0
        && (chars[word_start - 1].is_alphanumeric() || chars[word_start - 1] == '_')
    {
        word_start -= 1;
    }
    let mut word_end = char_idx.min(chars.len());
    while word_end < chars.len() && (chars[word_end].is_alphanumeric() || chars[word_end] == '_') {
        word_end += 1;
    }
    let utf16 = |idx: usize| -> usize { chars.iter().take(idx).map(|c| c.len_utf16()).sum() };
    let line_len_utf16: usize = chars.iter().map(|c| c.len_utf16()).sum();
    // Enclosing brace block by token scan (strings/comments
    // never produce brace tokens).
    let toks = tokens_of(source);
    let mut block: Option<(Pos, Pos)> = None;
    let mut stack: Vec<Pos> = Vec::new();
    for t in &toks {
        let pos = span_pos(source, t.span);
        match t.tok {
            Tok::LBrace => stack.push(pos),
            Tok::RBrace => {
                if let Some(open) = stack.pop() {
                    if open.0 <= line && line <= pos.0 {
                        let candidate = (open, (pos.0, pos.1 + 1));
                        if block
                            .map(|(s, e)| (candidate.1 .0 - candidate.0 .0) <= (e.0 - s.0))
                            .unwrap_or(true)
                        {
                            block = Some(candidate);
                        }
                    }
                }
            }
            _ => {}
        }
    }
    let doc_end = doc_end_pos(source);
    let mut ranges: Vec<(Pos, Pos)> = vec![
        ((line, utf16(word_start)), (line, utf16(word_end))),
        ((line, 0), (line, line_len_utf16)),
    ];
    if let Some(b) = block {
        ranges.push(b);
    }
    ranges.push(((0, 0), doc_end));
    ranges.dedup();
    // Build nested JSON innermost-first.
    let mut json = String::new();
    for (idx, (s, e)) in ranges.iter().enumerate().rev() {
        let parent = if idx + 1 < ranges.len() {
            format!(",\"parent\":{json}")
        } else {
            String::new()
        };
        json = format!("{{\"range\":{}{}}}", range_json(*s, *e), parent);
    }
    json
}

/// Scan workspace roots for .yev files (bounded), returning
/// (uri, text) pairs. Open documents override disk copies in
/// the caller.
fn scan_workspace(roots: &[String]) -> Vec<(String, String)> {
    let mut out: Vec<(String, String)> = Vec::new();
    let mut stack: Vec<std::path::PathBuf> = roots.iter().map(std::path::PathBuf::from).collect();
    while let Some(dir) = stack.pop() {
        if out.len() >= 500 {
            break;
        }
        let Ok(entries) = std::fs::read_dir(&dir) else {
            continue;
        };
        let mut paths: Vec<std::path::PathBuf> =
            entries.filter_map(|e| e.ok().map(|e| e.path())).collect();
        paths.sort();
        for path in paths {
            let name = path
                .file_name()
                .map(|n| n.to_string_lossy().to_string())
                .unwrap_or_default();
            if path.is_dir() {
                if !matches!(name.as_str(), "target" | ".git" | "node_modules")
                    && !name.starts_with('.')
                {
                    stack.push(path);
                }
            } else if name.ends_with(".yev") {
                if let Ok(meta) = path.metadata() {
                    if meta.len() > 1024 * 1024 {
                        continue;
                    }
                }
                if let Ok(text) = std::fs::read_to_string(&path) {
                    out.push((path_to_uri(&path.to_string_lossy()), text));
                    if out.len() >= 500 {
                        break;
                    }
                }
            }
        }
    }
    out
}

/// Token-based declaration scan used when the document does
/// not parse — the normal state while typing (`p.` with the
/// cursor after the dot). Completion, signature help and
/// hover must still know the declarations around the cursor,
/// so this recovers top-level names, struct/class fields,
/// enum variants, impl/trait methods and function parameters
/// from tokens alone. Only used on parse failure; a parsing
/// document always uses the exact AST model.
fn fallback_decls(source: &str) -> Vec<DeclInfo> {
    let toks = tokens_of(source);
    let mut out: Vec<DeclInfo> = Vec::new();
    let ident_at = |i: usize| -> Option<(String, Span)> {
        match toks.get(i) {
            Some(t) => match &t.tok {
                Tok::Ident(name) => Some((name.clone(), t.span)),
                _ => None,
            },
            None => None,
        }
    };
    // Parameters of the parenthesized list starting at `open`.
    let params_at = |open: usize| -> Vec<(String, String)> {
        let mut params = Vec::new();
        let mut depth = 0i64;
        let mut i = open;
        let mut current: Vec<String> = Vec::new();
        let flush = |current: &mut Vec<String>, params: &mut Vec<(String, String)>| {
            if let Some(first) = current.first() {
                let ty = current
                    .iter()
                    .skip_while(|t| t.as_str() != ":")
                    .nth(1)
                    .cloned()
                    .unwrap_or_default();
                params.push((first.clone(), ty));
            }
            current.clear();
        };
        while i < toks.len() {
            match &toks[i].tok {
                Tok::LParen => depth += 1,
                Tok::RParen => {
                    depth -= 1;
                    if depth == 0 {
                        flush(&mut current, &mut params);
                        break;
                    }
                }
                Tok::Comma if depth == 1 => flush(&mut current, &mut params),
                Tok::Ident(name) if depth == 1 => current.push(name.clone()),
                Tok::Colon if depth == 1 => current.push(":".into()),
                _ => {}
            }
            i += 1;
        }
        params
    };
    let mut i = 0usize;
    // (container name, brace depth at which its members live)
    let mut containers: Vec<(String, i64, u32)> = Vec::new();
    let mut depth = 0i64;
    while i < toks.len() {
        match &toks[i].tok {
            Tok::LBrace => depth += 1,
            Tok::RBrace => {
                depth -= 1;
                containers.retain(|(_, member_depth, _)| *member_depth <= depth);
            }
            Tok::Fn
            | Tok::Struct
            | Tok::Enum
            | Tok::Trait
            | Tok::Interface
            | Tok::Class
            | Tok::Const
            | Tok::Type => {
                let kw = toks[i].tok.clone();
                if let Some((name, name_span)) = ident_at(i + 1) {
                    let (kind, is_top) = match kw {
                        Tok::Fn => {
                            if depth == 0 {
                                (12, true)
                            } else {
                                (6, false)
                            }
                        }
                        Tok::Struct => (23, true),
                        Tok::Enum => (10, true),
                        Tok::Trait | Tok::Interface => (11, true),
                        Tok::Class => (5, true),
                        Tok::Const => (14, true),
                        _ => (5, true),
                    };
                    let container = if is_top {
                        None
                    } else {
                        containers.last().map(|(c, _, _)| c.clone())
                    };
                    let params = if kw == Tok::Fn {
                        // Find the parameter list.
                        let mut j = i + 2;
                        while j < toks.len()
                            && toks[j].tok != Tok::LParen
                            && toks[j].tok != Tok::LBrace
                            && toks[j].tok != Tok::Semi
                        {
                            j += 1;
                        }
                        if toks.get(j).map(|t| &t.tok) == Some(&Tok::LParen) {
                            params_at(j)
                        } else {
                            Vec::new()
                        }
                    } else {
                        Vec::new()
                    };
                    let detail = detail_line(source, toks[i].span);
                    if !out
                        .iter()
                        .any(|d: &DeclInfo| d.name == name && d.name_span == name_span)
                    {
                        out.push(DeclInfo {
                            name: name.clone(),
                            kind,
                            name_span,
                            type_params: fallback_type_params(&detail, &name),
                            detail,
                            container,
                            params,
                            ty_name: if is_top { Some(name.clone()) } else { None },
                            is_top,
                        });
                    }
                    if matches!(
                        kw,
                        Tok::Struct | Tok::Enum | Tok::Trait | Tok::Interface | Tok::Class
                    ) {
                        // Members live one brace deeper than here;
                        // the opening brace is the next `{`.
                        containers.push((name, depth + 1, kind));
                    }
                }
            }
            Tok::Impl => {
                // impl [Trait for] Type { ... }
                let mut names: Vec<String> = Vec::new();
                let mut j = i + 1;
                while j < toks.len() && toks[j].tok != Tok::LBrace {
                    if let Tok::Ident(name) = &toks[j].tok {
                        if name != "for" {
                            names.push(name.clone());
                        }
                    }
                    j += 1;
                }
                if let Some(type_name) = names.last() {
                    containers.push((type_name.clone(), depth + 1, 5));
                }
            }
            Tok::Ident(name) => {
                // Field/variant inside a container at member depth.
                if let Some((container, member_depth, container_kind)) = containers.last() {
                    if depth == *member_depth {
                        let next = toks.get(i + 1).map(|t| &t.tok);
                        let prev = if i > 0 { Some(&toks[i - 1].tok) } else { None };
                        let is_field =
                            next == Some(&Tok::Colon) && matches!(container_kind, 23 | 5);
                        let is_variant = *container_kind == 10
                            && matches!(
                                next,
                                Some(Tok::Comma) | Some(Tok::LParen) | Some(Tok::RBrace)
                            )
                            && matches!(prev, Some(Tok::LBrace) | Some(Tok::Comma));
                        if (is_field || is_variant)
                            && !out
                                .iter()
                                .any(|d: &DeclInfo| d.name == *name && d.name_span == toks[i].span)
                        {
                            // Reconstruct the written field
                            // type (`List<T>`, `Box<Point>`)
                            // from tokens so generic
                            // substitution works mid-typing.
                            let field_ty = if is_field {
                                let mut ty = String::new();
                                let mut depth = 0i32;
                                let mut j = i + 2;
                                while j < toks.len() {
                                    match &toks[j].tok {
                                        Tok::Ident(n) => ty.push_str(n),
                                        Tok::Lt => {
                                            depth += 1;
                                            ty.push('<');
                                        }
                                        Tok::Gt => {
                                            depth -= 1;
                                            ty.push('>');
                                        }
                                        Tok::Comma if depth > 0 => ty.push_str(", "),
                                        Tok::Amp => ty.push('&'),
                                        _ => break,
                                    }
                                    j += 1;
                                }
                                if ty.is_empty() {
                                    None
                                } else {
                                    Some(ty)
                                }
                            } else {
                                None
                            };
                            let ty_name = if is_field {
                                field_ty.clone()
                            } else {
                                Some(container.clone())
                            };
                            let detail = match &field_ty {
                                Some(ty) => format!("{name}: {ty}"),
                                None => name.to_string(),
                            };
                            out.push(DeclInfo {
                                name: name.clone(),
                                kind: if is_field { 8 } else { 22 },
                                name_span: toks[i].span,
                                detail,
                                container: Some(container.clone()),
                                params: Vec::new(),
                                ty_name,
                                is_top: false,
                                type_params: Vec::new(),
                            });
                        }
                    }
                }
            }
            _ => {}
        }
        i += 1;
    }
    out
}

/// Token-based locals for unparseable documents: `let`/`var`
/// bindings with optional type annotation, function parameters
/// and `for` variables, scoped to the rest of the file (the
/// exact scope is unknowable without a parse; completion only
/// needs the names and types).
/// Reconstruct a written type from tokens at `start`
/// (`Box<Point>`, `&List<Int>`, `(Int, String)`).
fn token_type_at(toks: &[crate::lexer::Token], start: usize) -> Option<String> {
    let mut ty = String::new();
    let mut depth = 0i32;
    let mut j = start;
    while j < toks.len() {
        match &toks[j].tok {
            Tok::Ident(name) => ty.push_str(name),
            Tok::Lt | Tok::LParen => {
                depth += 1;
                ty.push(if toks[j].tok == Tok::Lt { '<' } else { '(' });
            }
            Tok::Gt | Tok::RParen => {
                if depth == 0 {
                    break;
                }
                depth -= 1;
                ty.push(if toks[j].tok == Tok::Gt { '>' } else { ')' });
                if depth == 0 && ty.contains('<') {
                    break;
                }
            }
            Tok::Comma if depth > 0 => ty.push_str(", "),
            Tok::Amp => ty.push('&'),
            _ => break,
        }
        j += 1;
    }
    if ty.is_empty() {
        None
    } else {
        Some(ty)
    }
}

/// Initializer type for a fallback (unparseable) binding:
/// a struct literal `Box { value: p }` takes `Box<Point>`
/// from the field value's local type, a plain name copies
/// its type, and a literal takes its literal type. This
/// keeps member completion working while typing `b.`
/// after `let b = Box { value: p };`.
fn fallback_initializer_type(
    toks: &[crate::lexer::Token],
    start: usize,
    decls: &[DeclInfo],
    locals: &[LocalInfo],
) -> Option<String> {
    match toks.get(start).map(|t| &t.tok) {
        Some(Tok::Int(_)) => Some("Int".to_string()),
        Some(Tok::Float(_)) => Some("Float".to_string()),
        Some(Tok::Str(_)) => Some("String".to_string()),
        Some(Tok::True) | Some(Tok::False) => Some("Bool".to_string()),
        Some(Tok::Ident(name)) => {
            if toks.get(start + 1).map(|t| &t.tok) == Some(&Tok::LBrace) {
                // Struct literal.
                let container = decls.iter().find(|d| d.is_top && &d.name == name);
                let Some(container) = container else {
                    return Some(name.clone());
                };
                if container.type_params.is_empty() {
                    return Some(name.clone());
                }
                let mut map: Vec<(String, String)> = Vec::new();
                let mut depth = 0i32;
                let mut j = start + 1;
                while j < toks.len() {
                    match &toks[j].tok {
                        Tok::LBrace => depth += 1,
                        Tok::RBrace => {
                            depth -= 1;
                            if depth == 0 {
                                break;
                            }
                        }
                        Tok::Ident(field)
                            if depth == 1
                                && toks.get(j + 1).map(|t| &t.tok) == Some(&Tok::Colon) =>
                        {
                            let value_ty = match toks.get(j + 2).map(|t| &t.tok) {
                                Some(Tok::Ident(value)) => locals
                                    .iter()
                                    .rev()
                                    .find(|l| &l.name == value)
                                    .and_then(|l| l.ty_name.clone()),
                                Some(Tok::Int(_)) => Some("Int".to_string()),
                                Some(Tok::Str(_)) => Some("String".to_string()),
                                _ => None,
                            };
                            if let (Some(member), Some(actual)) =
                                (member_decl(decls, name, field), value_ty)
                            {
                                if let Some(pattern) = &member.ty_name {
                                    unify_type_param(
                                        pattern,
                                        &actual,
                                        &container.type_params,
                                        &mut map,
                                    );
                                }
                            }
                        }
                        _ => {}
                    }
                    j += 1;
                }
                let mut args: Vec<String> = Vec::new();
                for param in &container.type_params {
                    match map.iter().find(|(n, _)| n == param) {
                        Some((_, value)) => args.push(value.clone()),
                        None => return Some(name.clone()),
                    }
                }
                Some(format!("{name}<{}>", args.join(", ")))
            } else if toks.get(start + 1).map(|t| &t.tok) == Some(&Tok::LParen) {
                // Call: return type from the declaration
                // detail line (`fn f(...) -> Ret {`), with
                // generic parameters inferred from
                // single-token arguments.
                let decl = decls
                    .iter()
                    .find(|d| d.is_top && &d.name == name && d.kind == 12)?;
                let ret = decl.detail.rsplit("->").next()?.trim();
                let ret = ret.trim_end_matches('{').trim().to_string();
                if ret.is_empty() {
                    return None;
                }
                let mut call_decl = decl.clone();
                call_decl.ty_name = Some(ret);
                // Parameter types from the detail line are
                // not in fallback params reliably; infer
                // only when params carry types.
                let arg_types = token_arg_types(
                    toks,
                    start + 1,
                    {
                        let mut depth = 0i32;
                        let mut close = toks.len().saturating_sub(1);
                        for (k, tok) in toks.iter().enumerate().skip(start + 1) {
                            match tok.tok {
                                Tok::LParen => depth += 1,
                                Tok::RParen => {
                                    depth -= 1;
                                    if depth == 0 {
                                        close = k;
                                        break;
                                    }
                                }
                                _ => {}
                            }
                        }
                        close
                    },
                    toks[start].span,
                    decls,
                    locals,
                );
                generic_call_return(&call_decl, None, &arg_types).or(call_decl.ty_name)
            } else {
                locals
                    .iter()
                    .rev()
                    .find(|l| &l.name == name)
                    .and_then(|l| l.ty_name.clone())
            }
        }
        _ => None,
    }
}

fn fallback_locals_with(source: &str, decls: &[DeclInfo]) -> Vec<LocalInfo> {
    let toks = tokens_of(source);
    let decls = decls.to_vec();
    let mut out: Vec<LocalInfo> = Vec::new();
    let eof = Span::new(usize::MAX / 2, 1);
    let mut i = 0usize;
    while i < toks.len() {
        match &toks[i].tok {
            Tok::Let | Tok::Var => {
                let kw = if toks[i].tok == Tok::Let {
                    "let"
                } else {
                    "var"
                };
                if let Some(t) = toks.get(i + 1) {
                    if let Tok::Ident(name) = &t.tok {
                        let ty_name = if toks.get(i + 2).map(|t| &t.tok) == Some(&Tok::Colon) {
                            token_type_at(&toks, i + 3)
                        } else {
                            // `let b = Box { value: p };`
                            // while typing `b.` below.
                            let mut eq = None;
                            let mut j = i + 2;
                            while j < toks.len()
                                && toks[j].tok != Tok::Semi
                                && toks[j].span.line == toks[i].span.line
                            {
                                if toks[j].tok == Tok::Eq {
                                    eq = Some(j);
                                    break;
                                }
                                j += 1;
                            }
                            eq.and_then(|at| fallback_initializer_type(&toks, at + 1, &decls, &out))
                        };
                        out.push(LocalInfo {
                            name: name.clone(),
                            name_span: t.span,
                            detail: match &ty_name {
                                Some(ty) => format!("{kw} {name}: {ty}"),
                                None => format!("{kw} {name}"),
                            },
                            ty_name,
                            scope_start: toks[i].span,
                            scope_end: eof,
                        });
                    }
                }
            }
            Tok::For => {
                if let Some(t) = toks.get(i + 1) {
                    if let Tok::Ident(name) = &t.tok {
                        out.push(LocalInfo {
                            name: name.clone(),
                            name_span: t.span,
                            detail: format!("for {name}"),
                            ty_name: None,
                            scope_start: toks[i].span,
                            scope_end: eof,
                        });
                    }
                }
            }
            Tok::Fn => {
                // Parameters: ident `:` type pairs in the list.
                let mut j = i + 1;
                while j < toks.len()
                    && toks[j].tok != Tok::LParen
                    && toks[j].tok != Tok::LBrace
                    && toks[j].tok != Tok::Semi
                {
                    j += 1;
                }
                if toks.get(j).map(|t| &t.tok) == Some(&Tok::LParen) {
                    let mut depth = 0i64;
                    let mut k = j;
                    while k < toks.len() {
                        match &toks[k].tok {
                            Tok::LParen => depth += 1,
                            Tok::RParen => {
                                depth -= 1;
                                if depth == 0 {
                                    break;
                                }
                            }
                            Tok::Ident(name)
                                if depth == 1
                                    && toks.get(k + 1).map(|t| &t.tok) == Some(&Tok::Colon) =>
                            {
                                let ty_name = match toks.get(k + 2) {
                                    Some(t) => match &t.tok {
                                        Tok::Ident(ty) => Some(ty.clone()),
                                        _ => None,
                                    },
                                    None => None,
                                };
                                out.push(LocalInfo {
                                    name: name.clone(),
                                    name_span: toks[k].span,
                                    detail: match &ty_name {
                                        Some(ty) => {
                                            format!("parameter {name}: {ty}")
                                        }
                                        None => format!("parameter {name}"),
                                    },
                                    ty_name,
                                    scope_start: toks[i].span,
                                    scope_end: eof,
                                });
                            }
                            _ => {}
                        }
                        k += 1;
                    }
                }
            }
            _ => {}
        }
        i += 1;
    }
    out
}

// ---- closure stage 8: call/type hierarchy, code lens ----
// The stage-2 LSP remainders closable here. Cross-file since
// closure batch 15: prepare resolves a declaration in the
// file or its transitive imports, incoming calls and
// subtypes scan the declaring file plus workspace/open
// importers (transitive), outgoing calls and supertypes
// resolve callees/parents through the declaring file's
// imports. An importer declaring its own same-named
// top-level symbol shadows the import and is skipped, as
// in cross-file references; unknown names are never
// guessed. Item `data` carries the container so a method
// target stays distinct from a free function.

struct CallableUnit {
    name: String,
    container: Option<String>,
    kind: u32,
    name_span: Span,
    start_line: usize,
    end_line: usize,
}

fn callable_units(source: &str) -> Vec<CallableUnit> {
    let mut units = Vec::new();
    let Some(prog) = parse_doc(source) else {
        return units;
    };
    let push = |name: &str,
                container: Option<String>,
                kind: u32,
                span: Span,
                units: &mut Vec<CallableUnit>| {
        if name.starts_with('$') {
            return;
        }
        if let Some(name_span) = name_token_span(source, name, span) {
            units.push(CallableUnit {
                name: name.to_string(),
                container,
                kind,
                name_span,
                start_line: span.line.saturating_sub(1),
                end_line: decl_end_pos(source, span, true).0,
            });
        }
    };
    for item in &prog.items {
        match item {
            Item::Fn(f) => push(&f.name, None, 12, f.span, &mut units),
            Item::Impl(im) => {
                for m in &im.methods {
                    push(&m.name, Some(im.type_name.clone()), 6, m.span, &mut units);
                }
            }
            Item::Class(c) => {
                for m in &c.methods {
                    push(
                        &m.decl.name,
                        Some(c.name.clone()),
                        6,
                        m.decl.span,
                        &mut units,
                    );
                }
            }
            Item::Trait(t) => {
                for m in &t.methods {
                    push(&m.name, Some(t.name.clone()), 6, m.span, &mut units);
                }
            }
            _ => {}
        }
    }
    units
}

fn hierarchy_item_json(
    source: &str,
    uri: &str,
    name: &str,
    kind: u32,
    name_span: Span,
    detail: &str,
) -> String {
    hierarchy_item_json_in(source, uri, name, kind, name_span, detail, None)
}

#[allow(clippy::too_many_arguments)]
fn hierarchy_item_json_in(
    source: &str,
    uri: &str,
    name: &str,
    kind: u32,
    name_span: Span,
    detail: &str,
    container: Option<&str>,
) -> String {
    let range = range_json(
        span_pos(source, name_span),
        span_end_pos(source, name_span, name),
    );
    let container_json = match container {
        Some(container) => format!("\"{}\"", json_escape(container)),
        None => "null".to_string(),
    };
    format!(
        "{{\"name\":\"{}\",\"kind\":{},\"detail\":\"{}\",\"uri\":\"{}\",\"range\":{},\"selectionRange\":{},\"data\":{{\"name\":\"{}\",\"container\":{}}}}}",
        json_escape(name),
        kind,
        json_escape(detail),
        json_escape(uri),
        range,
        range,
        json_escape(name),
        container_json
    )
}

/// The file itself plus its transitive imports (open
/// buffers win over disk), breadth-first so closer
/// declarations shadow same-named ones further away.
fn hierarchy_import_files(
    source: &str,
    uri: &str,
    docs: &std::collections::HashMap<String, String>,
) -> Vec<(String, String)> {
    let mut files: Vec<(String, String)> = vec![(uri.to_string(), source.to_string())];
    let mut visited: Vec<String> = vec![uri_to_path(uri)];
    let mut index = 0;
    while index < files.len() && files.len() < 64 {
        let (file_uri, text) = files[index].clone();
        index += 1;
        for (written, _) in imports_of(&text) {
            if let Some((import_uri, import_text)) = read_import(&file_uri, docs, &written) {
                let path = uri_to_path(&import_uri);
                if !visited.contains(&path) {
                    visited.push(path);
                    files.push((import_uri, import_text));
                }
            }
        }
    }
    files
}

/// Does `text` (at `file_uri`) import `target_path`,
/// directly or transitively?
fn hierarchy_imports_target(
    file_uri: &str,
    text: &str,
    target_path: &str,
    docs: &std::collections::HashMap<String, String>,
) -> bool {
    hierarchy_import_files(text, file_uri, docs)
        .iter()
        .skip(1)
        .any(|(uri, _)| uri_to_path(uri) == target_path)
}

/// Workspace/open files that import the target file
/// (transitively), excluding the target itself. Open
/// buffers win over the disk scan, as in cross-file
/// references.
fn hierarchy_importer_files(
    target_uri: &str,
    docs: &std::collections::HashMap<String, String>,
    roots: &[String],
) -> Vec<(String, String)> {
    let target_path = uri_to_path(target_uri);
    let mut files: Vec<(String, String)> = Vec::new();
    let open_paths: Vec<String> = docs.keys().map(|uri| uri_to_path(uri)).collect();
    for (uri, text) in scan_workspace(roots) {
        if !open_paths.contains(&uri_to_path(&uri)) {
            files.push((uri, text));
        }
    }
    let mut uris: Vec<&String> = docs.keys().collect();
    uris.sort();
    for uri in uris {
        files.push((uri.clone(), docs[uri].clone()));
    }
    files
        .into_iter()
        .filter(|(uri, text)| {
            uri_to_path(uri) != target_path
                && hierarchy_imports_target(uri, text, &target_path, docs)
        })
        .collect()
}

/// Call sites of `name` inside `unit`: identifier tokens
/// followed by `(`, excluding the unit's own declaration name.
/// A free function must not be a member access (`x.name(` is a
/// method call); a method target accepts member calls.
fn call_sites_in(source: &str, unit: &CallableUnit, name: &str, member: bool) -> Vec<(Pos, Pos)> {
    let toks = tokens_of(source);
    let mut out = Vec::new();
    for (i, t) in toks.iter().enumerate() {
        if !matches!(&t.tok, Tok::Ident(n) if n == name) {
            continue;
        }
        let line = t.span.line.saturating_sub(1);
        if line < unit.start_line || line > unit.end_line {
            continue;
        }
        if t.span == unit.name_span && unit.name == name {
            continue;
        }
        let prev = if i > 0 { Some(&toks[i - 1].tok) } else { None };
        let next = toks.get(i + 1).map(|t| &t.tok);
        if next != Some(&Tok::LParen) {
            continue;
        }
        match prev {
            Some(Tok::Fn) => continue,
            Some(Tok::Dot) | Some(Tok::ColonColon) if !member => continue,
            _ => {}
        }
        out.push((span_pos(source, t.span), span_end_pos(source, t.span, name)));
    }
    out
}

fn prepare_call_hierarchy(
    source: &str,
    uri: &str,
    line: usize,
    character: usize,
    docs: &std::collections::HashMap<String, String>,
) -> String {
    let word = word_at(source, line, character);
    if word.is_empty() {
        return "null".to_string();
    }
    // The file, then its transitive imports: a use site of
    // an imported function prepares the imported item.
    let files = hierarchy_import_files(source, uri, docs);
    let mut methods: Vec<(usize, CallableUnit)> = Vec::new();
    for (index, (file_uri, text)) in files.iter().enumerate() {
        for unit in callable_units(text) {
            if unit.name != word {
                continue;
            }
            if unit.container.is_none() {
                return format!(
                    "[{}]",
                    hierarchy_item_json_in(
                        text,
                        file_uri,
                        &unit.name,
                        unit.kind,
                        unit.name_span,
                        "",
                        None
                    )
                );
            }
            methods.push((index, unit));
        }
    }
    // A unique method across the file and its imports.
    if methods.len() == 1 {
        let (index, unit) = &methods[0];
        let (file_uri, text) = &files[*index];
        return format!(
            "[{}]",
            hierarchy_item_json_in(
                text,
                file_uri,
                &unit.name,
                unit.kind,
                unit.name_span,
                unit.container.as_deref().unwrap_or(""),
                unit.container.as_deref()
            )
        );
    }
    "null".to_string()
}

#[allow(clippy::too_many_arguments)]
fn call_hierarchy_calls(
    source: &str,
    uri: &str,
    name: &str,
    container: Option<&str>,
    incoming: bool,
    docs: &std::collections::HashMap<String, String>,
    roots: &[String],
) -> String {
    let mut entries: Vec<String> = Vec::new();
    if incoming {
        let target_member = container.is_some()
            || !callable_units(source)
                .iter()
                .any(|u| u.name == name && u.container.is_none());
        let mut files = vec![(uri.to_string(), source.to_string())];
        files.extend(hierarchy_importer_files(uri, docs, roots));
        for (file_uri, text) in &files {
            let is_target = uri_to_path(file_uri) == uri_to_path(uri);
            if !is_target {
                // Shadowing: an importer declaring its own
                // same-named function (or its own type with
                // the method's container name) calls that,
                // not the target.
                let shadow = if target_member {
                    container.is_some_and(|container| {
                        all_decls(text)
                            .iter()
                            .any(|d| d.is_top && d.name == container)
                    })
                } else {
                    all_decls(text).iter().any(|d| d.is_top && d.name == name)
                };
                if shadow {
                    continue;
                }
            }
            for unit in callable_units(text) {
                let sites = call_sites_in(text, &unit, name, target_member);
                if sites.is_empty() {
                    continue;
                }
                let ranges = sites
                    .iter()
                    .map(|(s, e)| range_json(*s, *e))
                    .collect::<Vec<_>>()
                    .join(",");
                entries.push(format!(
                    "{{\"from\":{},\"fromRanges\":[{}]}}",
                    hierarchy_item_json_in(
                        text,
                        file_uri,
                        &unit.name,
                        unit.kind,
                        unit.name_span,
                        unit.container.as_deref().unwrap_or(""),
                        unit.container.as_deref()
                    ),
                    ranges
                ));
            }
        }
    } else {
        // Outgoing: callees of the named unit(s), resolved
        // in the declaring file or its transitive imports
        // (local free function first, then local method,
        // then imported free, then imported method).
        let files = hierarchy_import_files(source, uri, docs);
        let mut candidates: Vec<(usize, String, CallableUnit)> = Vec::new();
        for (index, (file_uri, text)) in files.iter().enumerate() {
            for unit in callable_units(text) {
                candidates.push((index, file_uri.clone(), unit));
            }
        }
        let mut by_callee: Vec<(String, Vec<(Pos, Pos)>)> = Vec::new();
        for unit in callable_units(source).iter().filter(|u| {
            u.name == name
                && match container {
                    Some(container) => u.container.as_deref() == Some(container),
                    None => true,
                }
        }) {
            let mut callee_names: Vec<String> = Vec::new();
            for (_, _, callee) in &candidates {
                if !callee_names.contains(&callee.name) {
                    callee_names.push(callee.name.clone());
                }
            }
            for callee_name in callee_names {
                let chosen = candidates
                    .iter()
                    .filter(|(_, _, c)| c.name == callee_name)
                    .min_by_key(|(index, _, c)| (*index > 0, c.container.is_some(), *index));
                let Some((_, _, callee)) = chosen else {
                    continue;
                };
                let member = callee.container.is_some();
                let sites = call_sites_in(source, unit, &callee_name, member);
                if sites.is_empty() {
                    continue;
                }
                match by_callee.iter_mut().find(|(n, _)| n == &callee_name) {
                    Some((_, all)) => all.extend(sites),
                    None => by_callee.push((callee_name, sites)),
                }
            }
        }
        for (callee_name, sites) in &by_callee {
            let Some((index, file_uri, callee)) = candidates
                .iter()
                .filter(|(_, _, c)| &c.name == callee_name)
                .min_by_key(|(index, _, c)| (*index > 0, c.container.is_some(), *index))
            else {
                continue;
            };
            let text = &files[*index].1;
            let ranges = sites
                .iter()
                .map(|(s, e)| range_json(*s, *e))
                .collect::<Vec<_>>()
                .join(",");
            entries.push(format!(
                "{{\"to\":{},\"fromRanges\":[{}]}}",
                hierarchy_item_json_in(
                    text,
                    file_uri,
                    &callee.name,
                    callee.kind,
                    callee.name_span,
                    callee.container.as_deref().unwrap_or(""),
                    callee.container.as_deref()
                ),
                ranges
            ));
        }
    }
    format!("[{}]", entries.join(","))
}

struct TypeUnit {
    name: String,
    kind: u32,
    name_span: Span,
    parents: Vec<(String, Span)>,
}

fn type_units(source: &str) -> Vec<TypeUnit> {
    let mut units = Vec::new();
    let Some(prog) = parse_doc(source) else {
        return units;
    };
    for item in &prog.items {
        let (name, kind, span, parents): (&str, u32, Span, Vec<(String, Span)>) = match item {
            Item::Struct(s) => (&s.name, 23, s.span, Vec::new()),
            Item::Enum(e) => (&e.name, 10, e.span, Vec::new()),
            Item::Trait(t) => (&t.name, 11, t.span, Vec::new()),
            Item::Class(c) => {
                let mut parents = Vec::new();
                if let Some((parent, pspan)) = &c.parent {
                    parents.push((parent.clone(), *pspan));
                }
                for (iface, ispan) in &c.implements {
                    parents.push((iface.clone(), *ispan));
                }
                (&c.name, 5, c.span, parents)
            }
            _ => continue,
        };
        if name.starts_with('$') {
            continue;
        }
        if let Some(name_span) = name_token_span(source, name, span) {
            units.push(TypeUnit {
                name: name.to_string(),
                kind,
                name_span,
                parents,
            });
        }
    }
    units
}

fn prepare_type_hierarchy(
    source: &str,
    uri: &str,
    line: usize,
    character: usize,
    docs: &std::collections::HashMap<String, String>,
) -> String {
    let word = word_at(source, line, character);
    if word.is_empty() {
        return "null".to_string();
    }
    for (file_uri, text) in hierarchy_import_files(source, uri, docs) {
        if let Some(unit) = type_units(&text).iter().find(|u| u.name == word) {
            return format!(
                "[{}]",
                hierarchy_item_json(&text, &file_uri, &unit.name, unit.kind, unit.name_span, "")
            );
        }
    }
    "null".to_string()
}

fn type_hierarchy_related(
    source: &str,
    uri: &str,
    name: &str,
    supertypes: bool,
    docs: &std::collections::HashMap<String, String>,
    roots: &[String],
) -> String {
    let mut entries: Vec<String> = Vec::new();
    if supertypes {
        if let Some(unit) = type_units(source).iter().find(|u| u.name == name) {
            let files = hierarchy_import_files(source, uri, docs);
            for (parent, pspan) in &unit.parents {
                let mut resolved: Option<String> = None;
                for (file_uri, text) in &files {
                    if let Some(decl) = type_units(text).iter().find(|u| &u.name == parent) {
                        resolved = Some(hierarchy_item_json(
                            text,
                            file_uri,
                            &decl.name,
                            decl.kind,
                            decl.name_span,
                            "",
                        ));
                        break;
                    }
                }
                match resolved {
                    Some(item) => entries.push(item),
                    // Unresolved in this file or its
                    // imports: still report the named
                    // supertype at its use site rather than
                    // hiding the inheritance edge.
                    None => entries.push(hierarchy_item_json(
                        source,
                        uri,
                        parent,
                        5,
                        *pspan,
                        "unresolved in this file",
                    )),
                }
            }
        }
    } else {
        let mut files = vec![(uri.to_string(), source.to_string())];
        files.extend(hierarchy_importer_files(uri, docs, roots));
        for (file_uri, text) in &files {
            let is_target = uri_to_path(file_uri) == uri_to_path(uri);
            // An importer declaring its own type with the
            // target's name shadows the import: its
            // subtypes extend that type, not this one.
            if !is_target && type_units(text).iter().any(|u| u.name == name) {
                continue;
            }
            for unit in type_units(text) {
                if unit.parents.iter().any(|(p, _)| p == name) {
                    entries.push(hierarchy_item_json(
                        text,
                        file_uri,
                        &unit.name,
                        unit.kind,
                        unit.name_span,
                        "",
                    ));
                }
            }
        }
    }
    format!("[{}]", entries.join(","))
}

/// On-type indent edit for mid-typing code that does not
/// parse yet (closure batch 11): after a newline inside an
/// unclosed block, indent the new line to the brace depth;
/// a `}` typed at line start dedents to the depth it
/// closes to; a `{` reindents its own line to the depth
/// before it. Brace depth comes from lexer tokens, so
/// braces in strings/comments do not count. Returns the
/// JSON edit list, `[]` when nothing should change.
fn on_type_indent_edits(
    source: &str,
    line: usize,
    character: usize,
    ch: &str,
    tab_size: usize,
    insert_spaces: bool,
) -> String {
    let lines: Vec<&str> = source.lines().collect();
    let Some(line_text) = lines.get(line) else {
        return "[]".to_string();
    };
    let toks = tokens_of(source);
    // Depth of braces strictly before the cursor
    // (position is 0-based line / UTF-16 character).
    let cursor = Span::new(line + 1, char_index_at_utf16(line_text, character) + 1);
    let mut depth: i64 = 0;
    let mut depth_before_line: i64 = 0;
    for tok in &toks {
        if tok.span.line <= line {
            match tok.tok {
                Tok::LBrace => depth_before_line += 1,
                Tok::RBrace => depth_before_line -= 1,
                _ => {}
            }
        }
        if span_le(tok.span, cursor) && tok.span != cursor {
            match tok.tok {
                Tok::LBrace => depth += 1,
                Tok::RBrace => depth -= 1,
                _ => {}
            }
        }
    }
    let want_depth = match ch {
        "\n" => depth,
        // The typed `}` is before the cursor, so `depth`
        // is already the depth it closes to.
        "}" => {
            if !line_text.trim_start().starts_with('}') {
                return "[]".to_string();
            }
            depth
        }
        "{" => depth_before_line,
        _ => return "[]".to_string(),
    };
    if want_depth < 0 {
        return "[]".to_string();
    }
    let unit = if insert_spaces {
        " ".repeat(tab_size)
    } else {
        "\t".to_string()
    };
    let indent = unit.repeat(want_depth as usize);
    let leading_len = line_text.len() - line_text.trim_start().len();
    if line_text[..leading_len] == indent {
        return "[]".to_string();
    }
    let leading_utf16 = line_text[..leading_len].encode_utf16().count();
    format!(
        "[{{\"range\":{},\"newText\":\"{}\"}}]",
        range_json((line, 0), (line, leading_utf16)),
        json_escape(&indent)
    )
}

/// One lens per top-level declaration: reference count from the
/// same occurrence model as references/rename.
fn code_lenses(
    source: &str,
    uri: &str,
    docs: &std::collections::HashMap<String, String>,
) -> String {
    let mut lenses: Vec<String> = Vec::new();
    let decls = all_decls(source);
    for decl in decls.iter().filter(|d| d.is_top) {
        let refs = occurrences(source, &decl.name, decl.name_span, false).len();
        let title = if refs == 1 {
            "1 reference".to_string()
        } else {
            format!("{refs} references")
        };
        let pos = span_pos(source, decl.name_span);
        lenses.push(format!(
            "{{\"range\":{},\"command\":{{\"title\":\"{}\",\"command\":\"yev.showReferences\",\"arguments\":[\"{}\",{},{}]}}}}",
            range_json(pos, span_end_pos(source, decl.name_span, &decl.name)),
            title,
            json_escape(uri),
            pos.0,
            pos.1
        ));
        // Run lens for the entry point and test functions.
        if decl.kind == 12 && (decl.name == "main" || decl.name.starts_with("test_")) {
            let (title, command) = if decl.name == "main" {
                ("\u{25b6} run", "yev.run")
            } else {
                ("\u{25b6} run test", "yev.runTest")
            };
            lenses.push(format!(
                "{{\"range\":{},\"command\":{{\"title\":\"{}\",\"command\":\"{}\",\"arguments\":[\"{}\",\"{}\"]}}}}",
                range_json(pos, span_end_pos(source, decl.name_span, &decl.name)),
                title,
                command,
                json_escape(uri),
                json_escape(&decl.name)
            ));
        }
    }
    // Member reference lenses for every member: occurrences
    // are attributed by receiver type, so two types with a
    // same-named member each get their own count and
    // unknown receivers are not guessed (closure batch 11).
    // Receivers bound from imported functions attribute
    // too (batch 14); lenses themselves stay local.
    let inference = decls_with_imports(source, uri, docs);
    let locals = collect_locals_with(source, &inference);
    for decl in decls.iter().filter(|d| !d.is_top) {
        let refs = attributed_member_occurrences(source, decl, &inference, &locals, false).len();
        let title = if refs == 1 {
            "1 reference".to_string()
        } else {
            format!("{refs} references")
        };
        let pos = span_pos(source, decl.name_span);
        lenses.push(format!(
            "{{\"range\":{},\"command\":{{\"title\":\"{}\",\"command\":\"yev.showReferences\",\"arguments\":[\"{}\",{},{}]}}}}",
            range_json(pos, span_end_pos(source, decl.name_span, &decl.name)),
            title,
            json_escape(uri),
            pos.0,
            pos.1
        ));
    }
    format!("[{}]", lenses.join(","))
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
    fn occurrences_exclude_shadowed_local() {
        let src = "fn f(n: Int) -> Int { return n; }\n\
            fn main() -> Int { println(f(1)); return 0; }\n\
            fn shadow() -> Int { let f: Int = 5; return f + 1; }\n";
        let decls = top_level_decls(src);
        let f = decls.iter().find(|(n, _, _, _)| n == "f").unwrap();
        // Declaration + call; not the shadowing local's use.
        assert_eq!(occurrences(src, "f", f.2, true).len(), 2);
    }

    #[test]
    fn word_range_refuses_past_eol_and_whitespace() {
        let src = "fn helper() -> Int { return 0; }\n";
        assert!(word_range_at(src, 0, 500).is_none());
        // Cursor immediately after a word resolves that word;
        // whitespace further away resolves nothing.
        assert_eq!(word_range_at(src, 0, 2).unwrap().0, "fn");
        assert!(word_range_at("fn  helper() -> Int { return 0; }\n", 0, 3).is_none());
        let (word, start, end) = word_range_at(src, 0, 3).unwrap();
        assert_eq!(word, "helper");
        assert_eq!((start, end), ((0, 3), (0, 9)));
        // Immediately after the word still resolves.
        assert_eq!(word_range_at(src, 0, 9).unwrap().0, "helper");
    }

    #[test]
    fn fallback_decls_cover_unparseable_code() {
        // Mid-typing: `p.` does not parse.
        let src = "struct Point { x: Int, y: Int }\n\
            fn main() -> Int { let p: Point = Point { x: 1, y: 2 }; println(p.); return 0; }\n";
        assert!(parse_doc(src).is_none());
        let decls = all_decls(src);
        assert!(decls.iter().any(|d| d.is_top && d.name == "Point"));
        assert!(decls
            .iter()
            .any(|d| !d.is_top && d.name == "x" && d.container.as_deref() == Some("Point")));
        let col = src.lines().nth(1).unwrap().find("p.").unwrap() + 2;
        let items = completion_items(
            src,
            "file:///tmp/x.yev",
            &std::collections::HashMap::new(),
            1,
            col,
        );
        assert!(items.iter().any(|i| i.contains("\"x\"")));
        assert!(!items.iter().any(|i| i.contains("\"fn\"")));
    }

    #[test]
    fn completion_contexts() {
        let src = "enum Shape { Circle(Int), Square }\n\
            fn main() -> Int { let s: String = \"x\"; println(s.upper()); return 0; }\n";
        // Inside the string: nothing.
        let in_string = completion_items(
            src,
            "file:///tmp/x.yev",
            &std::collections::HashMap::new(),
            1,
            36,
        );
        assert!(in_string.is_empty(), "{in_string:?}");
        // After Shape::: variants only (unparseable tail).
        let typing =
            "enum Shape { Circle(Int), Square }\nfn main() -> Int { let s: Shape = Shape::";
        let col = typing.lines().nth(1).unwrap().len();
        let items = completion_items(
            typing,
            "file:///tmp/x.yev",
            &std::collections::HashMap::new(),
            1,
            col,
        );
        assert_eq!(items.len(), 2, "{items:?}");
    }

    #[test]
    fn uri_round_trip_with_spaces_and_arabic() {
        let path = "/tmp/my dir/\u{645}\u{644}\u{641}.yev";
        let uri = path_to_uri(path);
        assert!(uri.starts_with("file:///tmp/my%20dir/"), "{uri}");
        assert_eq!(uri_to_path(&uri), path);
        assert_eq!(uri_to_path("file://localhost/tmp/x.yev"), "/tmp/x.yev");
    }

    #[test]
    fn generic_receiver_substitution() {
        // Closure batch 11: Box<Point>.value is Point,
        // generic calls infer from arguments, and a
        // generic struct literal takes Box<Point>.
        let src = "struct Point { x: Int }\n\
            struct Box<T> { value: T }\n\
            fn identity<T>(v: T) -> T { return v; }\n\
            fn wrap<T>(v: T) -> List<T> { return [v]; }\n\
            fn main() -> Int {\n\
            \x20   let p = Point { x: 1 };\n\
            \x20   let b = Box { value: p };\n\
            \x20   let q = b.value;\n\
            \x20   let r = identity(p);\n\
            \x20   let xs = wrap(p);\n\
            \x20   return q.x + r.x + xs[0].x;\n\
            }\n";
        let decls = all_decls(src);
        let box_decl = decls.iter().find(|d| d.name == "Box").unwrap();
        assert_eq!(box_decl.type_params, ["T"]);
        let locals = collect_locals(src);
        let ty_of = |name: &str| {
            locals
                .iter()
                .find(|l| l.name == name)
                .and_then(|l| l.ty_name.clone())
        };
        assert_eq!(ty_of("b").as_deref(), Some("Box<Point>"));
        assert_eq!(ty_of("q").as_deref(), Some("Point"));
        assert_eq!(ty_of("r").as_deref(), Some("Point"));
        assert_eq!(ty_of("xs").as_deref(), Some("List<Point>"));
        // Hover on b.value shows the substituted type.
        let line = src.lines().position(|l| l.contains("b.value")).unwrap();
        let col = src.lines().nth(line).unwrap().find("value").unwrap();
        let mut docs = std::collections::HashMap::new();
        docs.insert("file:///tmp/x.yev".to_string(), src.to_string());
        let resolved =
            resolve_at(src, "file:///tmp/x.yev", &docs, line, col + 1).expect("b.value resolves");
        assert!(resolved.3.detail.contains("Point"), "{}", resolved.3.detail);
        assert_eq!(resolved.3.ty_name.as_deref(), Some("Point"));
    }

    #[test]
    fn member_lens_attributed_by_receiver() {
        // Two types share the member name `x`; each lens
        // counts only its own receiver's uses.
        let src = "struct A { x: Int }\n\
            struct B { x: Int }\n\
            fn main() -> Int {\n\
            \x20   let a = A { x: 1 };\n\
            \x20   let b = B { x: 2 };\n\
            \x20   return a.x + a.x + b.x;\n\
            }\n";
        let lenses = code_lenses(src, "file:///tmp/x.yev", &std::collections::HashMap::new());
        // A.x: literal field + two a.x = 3; B.x: literal + b.x = 2.
        assert!(lenses.contains("\"3 references\""), "{lenses}");
        assert!(lenses.contains("\"2 references\""), "{lenses}");
    }

    #[test]
    fn shared_member_rename_attributed_by_receiver() {
        // Closure batch 13: references/rename for a member
        // name shared by two types touch only the owning
        // type's occurrences, in the declaring file and in
        // an importer that does not declare the member.
        let src = "struct A { x: Int }\n\
            struct B { x: Int }\n\
            fn main() -> Int {\n\
            \x20   let a = A { x: 1 };\n\
            \x20   let b = B { x: 2 };\n\
            \x20   return a.x + a.x + b.x;\n\
            }\n";
        let decls = all_decls(src);
        let a_x = decls
            .iter()
            .find(|d| d.name == "x" && d.container.as_deref() == Some("A"))
            .unwrap();
        let occs =
            attributed_member_occurrences_ex(src, "x", Some("A"), Some(a_x.name_span), false, true);
        // Declaration + A literal field + two a.x; no B.x.
        assert_eq!(occs.len(), 4, "{occs:?}");
        let importer = "import \"a.yev\";\n\
            fn use_it(a: A, b: B) -> Int { return a.x + b.x; }\n";
        let occs = attributed_member_occurrences_ex(importer, "x", Some("A"), None, false, true);
        assert_eq!(occs.len(), 1, "{occs:?}");
    }

    #[test]
    fn on_type_indent_unclosed_block() {
        // Mid-typing: the block is unclosed, so the full
        // formatter cannot run; the new line still indents.
        let src = "fn main() -> Int {\nreturn 0;\n";
        let edits = on_type_indent_edits(src, 1, 0, "\n", 4, true);
        assert!(edits.contains("\"    \""), "{edits}");
        // A closing brace at line start dedents to depth 0.
        let src2 = "fn main() -> Int {\n    return 0;\n        }\n";
        let edits2 = on_type_indent_edits(src2, 2, 9, "}", 4, true);
        assert!(edits2.contains("\"newText\":\"\""), "{edits2}");
        // Non-structural trigger: no-op.
        assert_eq!(on_type_indent_edits(src, 1, 0, "x", 4, true), "[]");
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
            assert!(chunk[2] > 0 && chunk[3] < 10);
            let _ = col;
        }
        assert!(line >= 7);
    }

    #[test]
    fn generic_params_bind_from_expected_return() {
        // Closure batch 16: `empty_box<T>() -> Box<T>` has no
        // argument to bind T; the expected type binds it.
        let src = "struct Point { x: Int }\n\
            struct Box<T> { value: T }\n\
            fn empty_box<T>() -> Box<T> { return Box { value: Point { x: 0 } }; }\n\
            fn id_box<T>(b: Box<T>) -> Box<T> { return b; }\n\
            fn main() -> Int { let b = id_box(empty_box()); return b.value.x; }\n";
        let decls = decls_with_imports(src, "file:///t.yev", &std::collections::HashMap::new());
        let empty = decls.iter().find(|d| d.name == "empty_box").unwrap();
        assert_eq!(generic_call_return(empty, None, &[]), None);
        assert_eq!(
            generic_call_return_expected(empty, None, &[], Some("Box<Point>")).as_deref(),
            Some("Box<Point>")
        );
        // A conflicting expected type stays unknown.
        let pair_src = "struct Pair<T, U> { a: T, b: U }\n\
            fn make_pair<T, U>(a: T) -> Pair<T, U> { return Pair { a: a, b: a }; }\n";
        let decls =
            decls_with_imports(pair_src, "file:///t.yev", &std::collections::HashMap::new());
        let make = decls.iter().find(|d| d.name == "make_pair").unwrap();
        assert_eq!(
            generic_call_return_expected(
                make,
                None,
                &[Some("Int".into())],
                Some("Pair<Int, String>")
            )
            .as_deref(),
            Some("Pair<Int, String>")
        );
        assert_eq!(
            generic_call_return_expected(
                make,
                None,
                &[Some("Int".into())],
                Some("Pair<String, String>")
            ),
            None
        );
    }

    #[test]
    fn range_formatting_edits_stay_in_selection() {
        // Closure22 stage 9: equal-count hunks split per
        // line, deletions take their newline, insertions
        // carry theirs.
        let source = "fn a() -> Int {\nreturn 1;\n}\nfn b() -> Int {\nreturn 2;\n}\n";
        let formatted = "fn a() -> Int {\n    return 1;\n}\nfn b() -> Int {\n    return 2;\n}\n";
        // Selecting only line 1 edits only line 1, even
        // though line 4 would also change.
        let edits = range_format_edits(source, formatted, 1, 1);
        assert_eq!(edits, vec![((1, 0), (1, 9), "    return 1;".to_string())]);
        // Pure deletion removes the blank line's newline.
        let edits = range_format_edits("a\n\n\nb\n", "a\n\nb\n", 0, 3);
        assert_eq!(edits.len(), 1);
        assert_eq!(edits[0].2, "");
        assert_eq!(edits[0].1, (edits[0].0 .0 + 1, 0));
        // Pure insertion carries its newline; outside the
        // selection it is not returned.
        let edits = range_format_edits("a\nb\n", "a\n\nb\n", 0, 2);
        assert_eq!(edits, vec![((1, 0), (1, 0), "\n".to_string())]);
        assert!(range_format_edits("a\nb\n", "a\n\nb\n", 2, 2).is_empty());
        // Already formatted: no edits.
        assert!(range_format_edits(formatted, formatted, 0, 5).is_empty());
    }

    #[test]
    fn formatting_options_and_crlf_are_honored() {
        // Closure23 stage 9: trimTrailingWhitespace,
        // insertFinalNewline and trimFinalNewlines, and
        // a CRLF document keeps its newline convention.
        let base = FormatOptions {
            tab_size: 4,
            insert_spaces: true,
            trim_trailing_whitespace: None,
            insert_final_newline: None,
            trim_final_newlines: None,
        };
        let no_insert = FormatOptions {
            insert_final_newline: Some(false),
            ..FormatOptions {
                tab_size: 4,
                insert_spaces: true,
                trim_trailing_whitespace: None,
                insert_final_newline: None,
                trim_final_newlines: None,
            }
        };
        assert_eq!(apply_format_options("a\n".into(), "a", &no_insert), "a");
        let keep_final = FormatOptions {
            trim_final_newlines: Some(false),
            ..FormatOptions {
                tab_size: 4,
                insert_spaces: true,
                trim_trailing_whitespace: None,
                insert_final_newline: None,
                trim_final_newlines: None,
            }
        };
        assert_eq!(
            apply_format_options("a\n".into(), "a\n\n\n", &keep_final),
            "a\n\n\n"
        );
        let trim = FormatOptions {
            trim_trailing_whitespace: Some(true),
            trim_final_newlines: Some(true),
            ..base
        };
        assert_eq!(
            apply_format_options("a  \n\n\n".into(), "a\n", &trim),
            "a\n"
        );
        assert_eq!(with_doc_newline("a\nb\n", "x\r\ny\r\n"), "a\r\nb\r\n");
        assert_eq!(with_doc_newline("a\nb\n", "x\ny\n"), "a\nb\n");
    }
}
