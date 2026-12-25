//! Small HTTP/1.1 server core and client, std-only.
//! One request per connection (`Connection: close`), bounded header
//! and body sizes, read/write timeouts. No TLS, no keep-alive, no
//! chunked request bodies (501) — this is a local development tool
//! and a LAN registry, not a public web server.

use std::collections::HashMap;
use std::io::{Read, Write};
use std::net::{SocketAddr, TcpListener, TcpStream};
use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::Arc;
use std::time::Duration;

pub const MAX_HEADER: usize = 64 * 1024;
/// Publish bundles are base64, so allow more than the 32 MiB package
/// limit the registry enforces after decoding.
pub const MAX_BODY: usize = 48 * 1024 * 1024;
const MAX_CONNECTIONS: usize = 64;

pub struct Request {
    pub method: String,
    /// Raw path, still percent-encoded, without the query string.
    pub path: String,
    pub headers: HashMap<String, String>,
    pub body: Vec<u8>,
    pub peer: SocketAddr,
}

impl Request {
    pub fn header(&self, name: &str) -> Option<&str> {
        self.headers
            .get(&name.to_ascii_lowercase())
            .map(|s| s.as_str())
    }
    /// Percent-decoded path segments (empty segments dropped).
    /// A segment that decodes to contain `/`, `\` or NUL is an error:
    /// it is how path traversal would sneak past routing.
    pub fn segments(&self) -> Result<Vec<String>, String> {
        let mut out = Vec::new();
        for raw in self.path.split('/').filter(|s| !s.is_empty()) {
            let decoded = percent_decode(raw)?;
            if decoded.contains(['/', '\\', '\0']) {
                return Err(format!("illegal path segment `{raw}`"));
            }
            out.push(decoded);
        }
        Ok(out)
    }
}

pub struct Response {
    pub status: u16,
    pub content_type: &'static str,
    pub body: Vec<u8>,
}

impl Response {
    pub fn json(status: u16, body: String) -> Response {
        Response {
            status,
            content_type: "application/json; charset=utf-8",
            body: body.into_bytes(),
        }
    }
    pub fn error(status: u16, message: &str) -> Response {
        Response::json(
            status,
            format!("{{\"error\":{}}}\n", crate::json::quoted(message)),
        )
    }
    pub fn text(status: u16, content_type: &'static str, body: Vec<u8>) -> Response {
        Response {
            status,
            content_type,
            body,
        }
    }
}

fn reason(status: u16) -> &'static str {
    match status {
        200 => "OK",
        201 => "Created",
        400 => "Bad Request",
        401 => "Unauthorized",
        403 => "Forbidden",
        404 => "Not Found",
        405 => "Method Not Allowed",
        409 => "Conflict",
        413 => "Payload Too Large",
        415 => "Unsupported Media Type",
        500 => "Internal Server Error",
        501 => "Not Implemented",
        503 => "Service Unavailable",
        _ => "Status",
    }
}

fn find_subslice(haystack: &[u8], needle: &[u8]) -> Option<usize> {
    haystack.windows(needle.len()).position(|w| w == needle)
}

pub fn percent_decode(text: &str) -> Result<String, String> {
    let bytes = text.as_bytes();
    let mut out = Vec::with_capacity(bytes.len());
    let mut i = 0;
    while i < bytes.len() {
        if bytes[i] == b'%' {
            let hex = text
                .get(i + 1..i + 3)
                .ok_or_else(|| format!("truncated percent-encoding in `{text}`"))?;
            let byte = u8::from_str_radix(hex, 16)
                .map_err(|_| format!("invalid percent-encoding in `{text}`"))?;
            out.push(byte);
            i += 3;
        } else {
            out.push(bytes[i]);
            i += 1;
        }
    }
    String::from_utf8(out).map_err(|_| format!("path segment `{text}` is not valid UTF-8"))
}

pub fn percent_encode_segment(segment: &str) -> String {
    let mut out = String::new();
    for b in segment.bytes() {
        match b {
            b'A'..=b'Z' | b'a'..=b'z' | b'0'..=b'9' | b'-' | b'.' | b'_' | b'~' => {
                out.push(b as char)
            }
            _ => out.push_str(&format!("%{b:02X}")),
        }
    }
    out
}

fn read_request(stream: &mut TcpStream, peer: SocketAddr) -> Result<Option<Request>, Response> {
    let mut buf: Vec<u8> = Vec::new();
    let mut chunk = [0u8; 16384];
    let header_end = loop {
        if let Some(pos) = find_subslice(&buf, b"\r\n\r\n") {
            break pos + 4;
        }
        if buf.len() > MAX_HEADER {
            return Err(Response::error(413, "request header too large"));
        }
        match stream.read(&mut chunk) {
            Ok(0) => {
                if buf.is_empty() {
                    return Ok(None); // peer connected and went away
                }
                return Err(Response::error(400, "connection closed mid-request"));
            }
            Ok(n) => buf.extend_from_slice(&chunk[..n]),
            Err(_) => return Err(Response::error(400, "cannot read request")),
        }
    };
    let header_text = String::from_utf8_lossy(&buf[..header_end]).to_string();
    let mut lines = header_text.lines();
    let request_line = lines.next().unwrap_or("");
    let mut parts = request_line.split_whitespace();
    let (Some(method), Some(target), Some(version)) = (parts.next(), parts.next(), parts.next())
    else {
        return Err(Response::error(400, "malformed request line"));
    };
    if !version.starts_with("HTTP/1.") {
        return Err(Response::error(400, "only HTTP/1.x is supported"));
    }
    let path = target.split(['?', '#']).next().unwrap_or("/").to_string();
    if !path.starts_with('/') {
        return Err(Response::error(400, "request path must start with /"));
    }
    let mut headers = HashMap::new();
    for line in lines {
        if let Some((key, value)) = line.split_once(':') {
            headers.insert(key.trim().to_ascii_lowercase(), value.trim().to_string());
        }
    }
    if headers
        .get("transfer-encoding")
        .is_some_and(|v| v.to_ascii_lowercase().contains("chunked"))
    {
        return Err(Response::error(
            501,
            "chunked request bodies are not supported; send Content-Length",
        ));
    }
    if headers
        .get("expect")
        .is_some_and(|v| v.eq_ignore_ascii_case("100-continue"))
    {
        let _ = stream.write_all(b"HTTP/1.1 100 Continue\r\n\r\n");
        let _ = stream.flush();
    }
    let content_length: usize = match headers.get("content-length") {
        Some(v) => v
            .parse()
            .map_err(|_| Response::error(400, "invalid Content-Length"))?,
        None => 0,
    };
    if content_length > MAX_BODY {
        return Err(Response::error(
            413,
            &format!(
                "request body over the {} MiB limit",
                MAX_BODY / (1024 * 1024)
            ),
        ));
    }
    let mut body = buf.split_off(header_end);
    while body.len() < content_length {
        match stream.read(&mut chunk) {
            Ok(0) => return Err(Response::error(400, "connection closed mid-body")),
            Ok(n) => body.extend_from_slice(&chunk[..n]),
            Err(_) => return Err(Response::error(400, "cannot read request body")),
        }
    }
    body.truncate(content_length);
    Ok(Some(Request {
        method: method.to_string(),
        path,
        headers,
        body,
        peer,
    }))
}

fn write_response(stream: &mut TcpStream, response: &Response, head_only: bool) {
    let header = format!(
        "HTTP/1.1 {} {}\r\nContent-Type: {}\r\nContent-Length: {}\r\n\
         Cache-Control: no-store\r\nX-Content-Type-Options: nosniff\r\nConnection: close\r\n\r\n",
        response.status,
        reason(response.status),
        response.content_type,
        response.body.len()
    );
    let _ = stream.write_all(header.as_bytes());
    if !head_only {
        let _ = stream.write_all(&response.body);
    }
    let _ = stream.flush();
}

/// Serve forever on `listener`, one thread per connection (bounded).
/// `handler` turns a request into a response; panics in a handler are
/// contained to that connection.
pub fn serve<F>(listener: TcpListener, handler: F)
where
    F: Fn(&Request) -> Response + Send + Sync + 'static,
{
    let handler = Arc::new(handler);
    let active = Arc::new(AtomicUsize::new(0));
    for stream in listener.incoming() {
        let Ok(mut stream) = stream else { continue };
        let peer = stream
            .peer_addr()
            .unwrap_or_else(|_| "127.0.0.1:0".parse().unwrap());
        if active.load(Ordering::SeqCst) >= MAX_CONNECTIONS {
            write_response(
                &mut stream,
                &Response::error(503, "too many concurrent connections"),
                false,
            );
            continue;
        }
        let handler = handler.clone();
        let active = active.clone();
        active.fetch_add(1, Ordering::SeqCst);
        std::thread::spawn(move || {
            let _ = stream.set_read_timeout(Some(Duration::from_secs(30)));
            let _ = stream.set_write_timeout(Some(Duration::from_secs(30)));
            match read_request(&mut stream, peer) {
                Ok(Some(request)) => {
                    let head_only = request.method == "HEAD";
                    let response = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
                        handler(&request)
                    }))
                    .unwrap_or_else(|_| Response::error(500, "internal server error"));
                    write_response(&mut stream, &response, head_only);
                }
                Ok(None) => {}
                Err(response) => write_response(&mut stream, &response, false),
            }
            active.fetch_sub(1, Ordering::SeqCst);
        });
    }
}

// ---------------------------------------------------------------------
// Client (used by `yev-studio publish`)
// ---------------------------------------------------------------------

pub struct ClientResponse {
    pub status: u16,
    pub body: Vec<u8>,
}

/// One HTTP/1.1 request to an `http://host[:port][/prefix]` base.
/// https is rejected: no TLS in a std-only client.
pub fn client_request(
    base_url: &str,
    method: &str,
    path: &str,
    body: Option<&[u8]>,
    bearer_token: Option<&str>,
) -> Result<ClientResponse, String> {
    if base_url.starts_with("https://") {
        return Err(format!(
            "https registry `{base_url}` is not supported yet: the std-only client has no TLS; \
             use http:// on localhost or a trusted network"
        ));
    }
    let rest = base_url
        .strip_prefix("http://")
        .ok_or_else(|| format!("registry URL `{base_url}` must start with http://"))?;
    if rest.contains(['?', '#', '@']) {
        return Err(format!("registry URL `{base_url}` is malformed"));
    }
    let (authority, prefix) = match rest.find('/') {
        Some(i) => (&rest[..i], rest[i..].trim_end_matches('/')),
        None => (rest, ""),
    };
    if authority.is_empty() {
        return Err(format!("registry URL `{base_url}` has no host"));
    }
    use std::net::ToSocketAddrs;
    let with_port = if authority.starts_with('[') {
        if authority.contains("]:") {
            authority.to_string()
        } else {
            format!("{authority}:80")
        }
    } else if authority.contains(':') {
        authority.to_string()
    } else {
        format!("{authority}:80")
    };
    let addr = with_port
        .to_socket_addrs()
        .map_err(|e| format!("cannot resolve registry host `{authority}`: {e}"))?
        .next()
        .ok_or_else(|| format!("cannot resolve registry host `{authority}`"))?;
    let mut stream = TcpStream::connect_timeout(&addr, Duration::from_secs(5))
        .map_err(|e| format!("cannot connect to registry {base_url} ({addr}): {e}"))?;
    let _ = stream.set_read_timeout(Some(Duration::from_secs(30)));
    let _ = stream.set_write_timeout(Some(Duration::from_secs(30)));
    let body = body.unwrap_or(&[]);
    let mut request = format!(
        "{method} {prefix}{path} HTTP/1.1\r\nHost: {authority}\r\n\
         User-Agent: yev-studio\r\nAccept: application/json\r\nConnection: close\r\n"
    );
    if let Some(token) = bearer_token {
        request.push_str(&format!("Authorization: Bearer {token}\r\n"));
    }
    if method == "POST" || !body.is_empty() {
        request.push_str(&format!(
            "Content-Type: application/json\r\nContent-Length: {}\r\n",
            body.len()
        ));
    }
    request.push_str("\r\n");
    stream
        .write_all(request.as_bytes())
        .and_then(|_| stream.write_all(body))
        .map_err(|e| format!("cannot send request to registry {base_url}: {e}"))?;
    let mut raw = Vec::new();
    let mut chunk = [0u8; 16384];
    loop {
        let n = stream
            .read(&mut chunk)
            .map_err(|e| format!("cannot read from registry {base_url}: {e}"))?;
        if n == 0 {
            break;
        }
        raw.extend_from_slice(&chunk[..n]);
        if raw.len() > MAX_BODY {
            return Err(format!("registry {base_url} sent an oversized response"));
        }
    }
    let header_end = find_subslice(&raw, b"\r\n\r\n")
        .ok_or_else(|| format!("registry {base_url} sent a malformed response"))?
        + 4;
    let header_text = String::from_utf8_lossy(&raw[..header_end]).to_string();
    let status: u16 = header_text
        .lines()
        .next()
        .and_then(|l| l.split_whitespace().nth(1))
        .and_then(|s| s.parse().ok())
        .ok_or_else(|| format!("registry {base_url} sent a malformed status line"))?;
    let mut response_body = raw.split_off(header_end);
    if header_text
        .to_ascii_lowercase()
        .contains("transfer-encoding: chunked")
    {
        response_body = decode_chunked(&response_body)
            .ok_or_else(|| format!("registry {base_url} sent a malformed chunked body"))?;
    }
    Ok(ClientResponse {
        status,
        body: response_body,
    })
}

fn decode_chunked(data: &[u8]) -> Option<Vec<u8>> {
    let mut out = Vec::new();
    let mut rest = data;
    loop {
        let line_end = find_subslice(rest, b"\r\n")?;
        let size_text = std::str::from_utf8(&rest[..line_end]).ok()?;
        let size = usize::from_str_radix(size_text.split(';').next()?.trim(), 16).ok()?;
        rest = &rest[line_end + 2..];
        if size == 0 {
            return Some(out);
        }
        if rest.len() < size + 2 || &rest[size..size + 2] != b"\r\n" {
            return None;
        }
        out.extend_from_slice(&rest[..size]);
        rest = &rest[size + 2..];
    }
}
