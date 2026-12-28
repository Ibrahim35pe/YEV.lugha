# `std/smtp.yev`

YEV SMTP engine (written in YEV): SMTP client (RFC 5321)
with ESMTP extensions and a MIME message builder (RFC 2045-
2049), over the TCP syscalls.

Client: greeting, EHLO with extension parsing (STARTTLS,
AUTH mechanisms, SIZE, 8BITMIME, PIPELINING,
ENHANCEDSTATUSCODES, CHUNKING, SMTPUTF8) and HELO fallback,
AUTH PLAIN and AUTH LOGIN, MAIL FROM / RCPT TO / DATA with
dot-stuffing, RSET, NOOP, VRFY, QUIT. Multiline replies are
parsed strictly (one code, "-" continuations, final line),
and RFC 3463 enhanced status codes are surfaced.

Message builder: From/To/Cc/Subject (RFC 2047 encoded-words
for non-ASCII), text and/or HTML bodies (7bit when plain
ASCII, quoted-printable otherwise), multipart/alternative,
multipart/mixed with base64 attachments (RFC 2231 filename
encoding for non-ASCII names). Header injection (CR/LF in a
header value, address or filename) is refused, never sent.

Honest limits: no TLS, so STARTTLS is detected and reported
but cannot be completed here -- smtp_starttls refuses rather
than pretending; no BDAT/CHUNKING sending, no IDN/SMTPUTF8
addresses. Quoted-string local parts and IPv4/IPv6 address
literals are accepted (closure51-b).
tcp_connect only reaches "localhost" or a dotted IPv4
literal (see std/dns.yev).

## Status

**(3) not yet complete in the documents' full sense** — component `smtp`; audit basis: not in (1)/(2) audit lists; named remainders remain (closure33-audit counter). See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/smtp.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/smtp.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/smtp.yev (see docs/std/smtp.md).
// Build and run: yevc run examples/std/smtp.yev
// Expected stdout:
// code=250
// address_ok=true
import "../../std/smtp.yev";

fn main() -> Int {
    let reply = smtp_parse_reply(&"250 OK\r\n");
    println("code=" + to_string(reply.code));
    println("address_ok=" + to_string(smtp_validate_address(&"ibrahim@example.com")));
    return 0;
}
```

Output:

```output
code=250
address_ok=true
```

## Types

- `struct SmtpReply`
- `struct SmtpExtensions`
- `struct SmtpAttachment`
- `struct SmtpMessage`
- `struct SmtpConn`
- `struct SmtpConnectResult`
- `struct SmtpSendResult`

## Constants

`SMTP_MAX_LINE`, `SMTP_MAX_REPLY`

## Functions

63 top-level functions. Methods on the types above are documented by their declarations in `std/smtp.yev` and by `yevc doc std/smtp.yev`.

```text
fn smtp_join_pieces(parts: &List<String>) -> String
fn smtp_upper(s: &String) -> String
fn smtp_trim(s: &String) -> String
fn smtp_bytes_eq_at(s: &String, at: Int, prefix: &String) -> Bool
fn smtp_contains(haystack: &String, needle: &String) -> Bool
fn smtp_starts_with(s: &String, prefix: &String) -> Bool
fn smtp_split_lines(data: &String) -> List<String>
fn smtp_is_digit(b: Int) -> Bool
fn smtp_enhanced_status(text: &String) -> String
fn smtp_reply_incomplete() -> SmtpReply
fn smtp_reply_error(message: &String) -> SmtpReply
fn smtp_parse_reply(data: &String) -> SmtpReply
fn smtp_clone_strings(values: &List<String>) -> List<String>
fn smtp_reply_text(reply: &SmtpReply) -> String
fn smtp_no_extensions() -> SmtpExtensions
fn smtp_split_words(s: &String) -> List<String>
fn smtp_parse_int(text: &String) -> Int
fn smtp_parse_ehlo(reply: &SmtpReply) -> SmtpExtensions
fn smtp_auth_supported(ext: &SmtpExtensions, mechanism: &String) -> Bool
fn smtp_atext(b: Int) -> Bool
fn smtp_ipv4_literal_ok(s: &String, start: Int, end: Int) -> Bool
fn smtp_ipv6_literal_ok(s: &String, start: Int, end: Int) -> Bool
fn smtp_validate_address(address: &String) -> Bool
fn smtp_extract_address(text: &String) -> String
fn smtp_path(address: &String) -> String
fn smtp_header_safe(value: &String) -> Bool
fn smtp_is_ascii_printable(s: &String) -> Bool
fn smtp_utf8_sequence_len(b: Int) -> Int
fn smtp_encode_header_text(value: &String) -> String
fn smtp_hex_pair(b: Int) -> String
fn smtp_qp_encode(data: &String) -> String
fn smtp_base64_wrap(data: &String) -> String
fn smtp_dot_stuff(data: &String) -> String
fn smtp_data_payload(message: &String) -> String
fn smtp_dot_unstuff(data: &String) -> String
fn smtp_message(from_addr: &String, to: &List<String>, subject: &String, body: &String) -> SmtpMessage
fn smtp_validate_boundary(boundary: &String) -> Bool
fn smtp_validate_content_type(content_type: &String) -> Bool
fn smtp_percent_encode(s: &String) -> String
fn smtp_filename_parameter(filename: &String) -> String
fn smtp_body_is_7bit(body: &String) -> Bool
fn smtp_text_part(content_type: &String, body: &String) -> String
fn smtp_join_addresses(addresses: &List<String>) -> String
fn smtp_build_message(message: &SmtpMessage, boundary: &String) -> String
fn smtp_clone_extensions( ext: &SmtpExtensions) -> SmtpExtensions
fn smtp_clone_conn(conn: &SmtpConn) -> SmtpConn
fn smtp_dead_conn() -> SmtpConn
fn smtp_read_reply(conn: &mut SmtpConn) -> SmtpReply
fn smtp_command(conn: &mut SmtpConn, line: &String) -> SmtpReply
fn smtp_expect(conn: &mut SmtpConn, reply: &SmtpReply, want_code: Int, what: &String) -> Bool
fn smtp_connect(host: &String, port: Int, ehlo_name: &String) -> SmtpConnectResult
fn smtp_starttls_supported(conn: &SmtpConn) -> Bool
fn smtp_starttls(conn: &mut SmtpConn) -> Bool
fn smtp_auth_plain(conn: &mut SmtpConn, username: &String, password: &String) -> Bool
fn smtp_auth_login(conn: &mut SmtpConn, username: &String, password: &String) -> Bool
fn smtp_mail_from(conn: &mut SmtpConn, from_addr: &String, message_size: Int) -> SmtpReply
fn smtp_rcpt_to(conn: &mut SmtpConn, recipient: &String) -> SmtpReply
fn smtp_send(conn: &mut SmtpConn, from_addr: &String, recipients: &List<String>, message: &String) -> SmtpSendResult
fn smtp_rset(conn: &mut SmtpConn) -> Bool
fn smtp_noop(conn: &mut SmtpConn) -> Bool
fn smtp_vrfy(conn: &mut SmtpConn, address: &String) -> SmtpReply
fn smtp_quit(conn: &mut SmtpConn) -> Bool
fn smtp_conn_close(conn: &mut SmtpConn) -> Unit
```
