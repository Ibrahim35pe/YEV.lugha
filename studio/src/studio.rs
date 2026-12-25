//! YEV Studio: a local web IDE served by `yev-studio serve`.
//! Edit in the browser, then check / format / run through the real
//! `yevc` binary — diagnostics and program output come from the
//! actual compiler and the actual built program, nothing is mocked.
//!
//! Security posture: this executes code the user typed, on purpose,
//! like any local IDE. It binds 127.0.0.1 by default, caps source and
//! output sizes, and kills runaway programs after a timeout. There
//! is no sandbox: do not expose it to a network you do not trust.
//! The API refuses cross-origin requests (Origin / Sec-Fetch-Site
//! checks plus a JSON content-type requirement, so a web page the
//! user visits cannot POST code to the local Studio), and when a
//! publish token is configured the same token is required for
//! every /api call, so a non-loopback bind is not an open
//! code-execution endpoint.

use crate::http::{Request, Response};
use crate::json::{self, Json};
use std::io::{Read, Write};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::atomic::{AtomicU64, Ordering};
use std::time::{Duration, Instant};

const MAX_SOURCE: usize = 256 * 1024;
const MAX_STDIN: usize = 64 * 1024;
const MAX_OUTPUT: usize = 256 * 1024;
const CHECK_TIMEOUT: Duration = Duration::from_secs(15);
const RUN_TIMEOUT: Duration = Duration::from_secs(5);

pub struct Studio {
    pub yevc: PathBuf,
    /// When set, every /api call must present this token
    /// (`Authorization: Bearer <token>` or `X-Yev-Token`).
    pub token: Option<String>,
}

struct ProcResult {
    exit: Option<i32>,
    stdout: String,
    stderr: String,
    timed_out: bool,
    truncated: bool,
}

fn read_capped(mut pipe: impl Read + Send + 'static) -> std::thread::JoinHandle<(Vec<u8>, bool)> {
    std::thread::spawn(move || {
        let mut out = Vec::new();
        let mut truncated = false;
        let mut buf = [0u8; 8192];
        loop {
            match pipe.read(&mut buf) {
                Ok(0) => break,
                Ok(n) => {
                    if out.len() < MAX_OUTPUT {
                        let take = (MAX_OUTPUT - out.len()).min(n);
                        out.extend_from_slice(&buf[..take]);
                        if take < n {
                            truncated = true;
                        }
                    } else {
                        truncated = true;
                    }
                }
                Err(_) => break,
            }
        }
        (out, truncated)
    })
}

fn run_process(
    mut command: Command,
    stdin_data: Option<&str>,
    timeout: Duration,
) -> Result<ProcResult, String> {
    command
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());
    let mut child: Child = command.spawn().map_err(|e| {
        format!(
            "cannot start {}: {e}",
            command.get_program().to_string_lossy()
        )
    })?;
    // Write stdin on its own thread: a program that fills its
    // stdout pipe while not reading stdin would otherwise
    // deadlock against a blocking write here.
    let stdin_thread = child.stdin.take().map(|mut stdin| {
        let data = stdin_data.map(|d| d.as_bytes().to_vec());
        std::thread::spawn(move || {
            if let Some(data) = data {
                let _ = stdin.write_all(&data);
            }
            // Dropping stdin closes it: programs reading input
            // see EOF.
        })
    });
    let stdout_thread = child.stdout.take().map(read_capped);
    let stderr_thread = child.stderr.take().map(read_capped);
    let deadline = Instant::now() + timeout;
    let mut timed_out = false;
    let status = loop {
        match child.try_wait() {
            Ok(Some(status)) => break Some(status),
            Ok(None) => {
                if Instant::now() >= deadline {
                    timed_out = true;
                    let _ = child.kill();
                    break child.wait().ok();
                }
                std::thread::sleep(Duration::from_millis(10));
            }
            Err(_) => break None,
        }
    };
    let collect = |t: Option<std::thread::JoinHandle<(Vec<u8>, bool)>>| {
        t.and_then(|h| h.join().ok())
            .unwrap_or_else(|| (Vec::new(), false))
    };
    if let Some(handle) = stdin_thread {
        let _ = handle.join();
    }
    let (stdout, out_trunc) = collect(stdout_thread);
    let (stderr, err_trunc) = collect(stderr_thread);
    Ok(ProcResult {
        exit: status.and_then(|s| s.code()),
        stdout: String::from_utf8_lossy(&stdout).to_string(),
        stderr: String::from_utf8_lossy(&stderr).to_string(),
        timed_out,
        truncated: out_trunc || err_trunc,
    })
}

static TEMP_COUNTER: AtomicU64 = AtomicU64::new(0);

struct TempDir(PathBuf);

impl TempDir {
    fn new() -> Result<TempDir, String> {
        let n = TEMP_COUNTER.fetch_add(1, Ordering::SeqCst);
        let dir = std::env::temp_dir().join(format!(
            "yev-studio-{}-{}-{}",
            std::process::id(),
            n,
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .map(|d| d.as_nanos())
                .unwrap_or(0)
        ));
        std::fs::create_dir_all(&dir)
            .map_err(|e| format!("cannot create temp dir {}: {e}", dir.display()))?;
        Ok(TempDir(dir))
    }
}

impl Drop for TempDir {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.0);
    }
}

/// Replace temp paths in compiler output with `main.yev` so
/// diagnostics read like the editor buffer, not a temp location.
fn clean_output(text: &str, file: &Path) -> String {
    let mut out = text.replace(&file.to_string_lossy().to_string(), "main.yev");
    if let Some(dir) = file.parent() {
        out = out.replace(&format!("{}/", dir.to_string_lossy()), "");
    }
    out.replace("tests/main.yev", "main.yev")
}

/// Structured diagnostics parsed from compiler output lines
/// (`main.yev:LINE:COL: error[CODE]: message` and the warning
/// form), so the UI can list them and jump to the line instead
/// of showing only raw text.
fn diagnostics_json(stdout: &str, stderr: &str) -> String {
    let mut items: Vec<String> = Vec::new();
    for line in stdout.lines().chain(stderr.lines()) {
        // Find ":<line>:<col>: " after the file name.
        let bytes = line.as_bytes();
        let mut parsed: Option<(String, usize, usize, &str)> = None;
        for i in 0..bytes.len() {
            if bytes[i] != b':' {
                continue;
            }
            let rest = &line[i + 1..];
            let mut parts = rest.splitn(3, ':');
            let (Some(line_no), Some(col_no), Some(message)) =
                (parts.next(), parts.next(), parts.next())
            else {
                continue;
            };
            if let (Ok(line_no), Ok(col_no)) =
                (line_no.parse::<usize>(), col_no.parse::<usize>())
            {
                if message.starts_with(" error") || message.starts_with(" warning") {
                    parsed = Some((line[..i].to_string(), line_no, col_no, message.trim()));
                    break;
                }
            }
        }
        let Some((file, line_no, col_no, message)) = parsed else {
            continue;
        };
        let (severity, code, text) = if let Some(rest) = message.strip_prefix("error[") {
            match rest.split_once("]: ") {
                Some((code, text)) => ("error", code.to_string(), text),
                None => ("error", String::new(), message),
            }
        } else if let Some(rest) = message.strip_prefix("warning: ") {
            ("warning", String::new(), rest)
        } else {
            ("error", String::new(), message)
        };
        items.push(format!(
            "{{\"file\":{},\"line\":{},\"column\":{},\"severity\":{},\"code\":{},\"message\":{}}}",
            json::quoted(&file),
            line_no,
            col_no,
            json::quoted(severity),
            json::quoted(&code),
            json::quoted(text)
        ));
    }
    format!("[{}]", items.join(","))
}

fn result_json(phase: &str, result: &ProcResult, file: &Path) -> String {
    result_json_extra(phase, result, file, "")
}

fn result_json_extra(phase: &str, result: &ProcResult, file: &Path, extra: &str) -> String {
    let stdout = clean_output(&result.stdout, file);
    let stderr = clean_output(&result.stderr, file);
    format!(
        "{{\"ok\":{},\"phase\":{},\"exit\":{},\"timed_out\":{},\"truncated\":{},\
         \"stdout\":{},\"stderr\":{},\"diagnostics\":{}{}}}\n",
        result.exit == Some(0) && !result.timed_out,
        json::quoted(phase),
        result
            .exit
            .map(|c| c.to_string())
            .unwrap_or_else(|| "null".into()),
        result.timed_out,
        result.truncated,
        json::quoted(&stdout),
        json::quoted(&stderr),
        diagnostics_json(&stdout, &stderr),
        extra
    )
}

impl Studio {
    /// Refuse cross-origin and unauthenticated API calls.
    /// Studio executes code, so a page the user visits must not
    /// be able to POST to the local server (CSRF / DNS
    /// rebinding), and a token-configured server must not
    /// expose run/check/format/build/test without the token.
    fn guard(&self, request: &Request) -> Option<Response> {
        if let Some(site) = request.header("sec-fetch-site") {
            if site == "cross-site" {
                return Some(Response::error(
                    403,
                    "cross-site requests to the Studio API are refused",
                ));
            }
        }
        if let Some(origin) = request.header("origin") {
            // Origin is scheme://host[:port]; it must name the
            // same host the request was sent to.
            let origin_host = origin
                .split_once("://")
                .map(|(_, rest)| rest.split('/').next().unwrap_or(""))
                .unwrap_or("");
            let host = request.header("host").unwrap_or("");
            if origin_host.is_empty() || !origin_host.eq_ignore_ascii_case(host) {
                return Some(Response::error(
                    403,
                    "cross-origin requests to the Studio API are refused",
                ));
            }
        }
        if request.method == "POST" {
            let content_type = request.header("content-type").unwrap_or("");
            if !content_type
                .to_ascii_lowercase()
                .starts_with("application/json")
            {
                return Some(Response::error(
                    415,
                    "Studio API requests must use Content-Type: application/json",
                ));
            }
        }
        if let Some(token) = &self.token {
            let presented = request
                .header("authorization")
                .and_then(|value| value.strip_prefix("Bearer "))
                .or_else(|| request.header("x-yev-token"));
            if presented != Some(token.as_str()) {
                return Some(Response::error(
                    401,
                    "Studio API requires the configured token (Authorization: Bearer <token>)",
                ));
            }
        }
        None
    }

    /// Route /api/... requests. `segments` starts with "api".
    pub fn handle_api(&self, request: &Request, segments: &[String]) -> Response {
        if let Some(refusal) = self.guard(request) {
            return refusal;
        }
        match (request.method.as_str(), segments.get(1).map(|s| s.as_str())) {
            ("GET" | "HEAD", Some("health")) => self.health(),
            ("POST", Some("check")) => {
                self.with_source(request, |studio, file, _stdin, _expected| {
                    let mut cmd = Command::new(&studio.yevc);
                    cmd.arg("check").arg(file);
                    let result = run_process(cmd, None, CHECK_TIMEOUT)?;
                    Ok(result_json("check", &result, file))
                })
            }
            ("POST", Some("format")) => {
                self.with_source(request, |studio, file, _stdin, _expected| {
                    let mut cmd = Command::new(&studio.yevc);
                    cmd.arg("fmt").arg(file);
                    let result = run_process(cmd, None, CHECK_TIMEOUT)?;
                    if result.exit == Some(0) {
                        Ok(format!(
                            "{{\"ok\":true,\"phase\":\"format\",\"formatted\":{},\"stderr\":{},\"diagnostics\":[]}}\n",
                            json::quoted(&result.stdout),
                            json::quoted(&clean_output(&result.stderr, file))
                        ))
                    } else {
                        Ok(result_json("format", &result, file))
                    }
                })
            }
            ("POST", Some("build")) => {
                self.with_source(request, |studio, file, _stdin, _expected| {
                    let bin = file.with_file_name("program");
                    let mut build = Command::new(&studio.yevc);
                    build.arg("build").arg(file).arg("-o").arg(&bin);
                    let built = run_process(build, None, CHECK_TIMEOUT)?;
                    let size = std::fs::metadata(&bin).map(|m| m.len()).unwrap_or(0);
                    Ok(result_json_extra(
                        "build",
                        &built,
                        file,
                        &format!(",\"binary_size\":{size}"),
                    ))
                })
            }
            ("POST", Some("test")) => {
                self.with_source(request, |studio, file, _stdin, expected| {
                    // Real `yevc test`: the buffer becomes
                    // tests/main.yev and the expected stdout
                    // tests/main.expected in a temp project.
                    let dir = file.parent().ok_or("no temp dir")?;
                    let tests = dir.join("tests");
                    std::fs::create_dir_all(&tests)
                        .map_err(|e| format!("cannot create tests dir: {e}"))?;
                    let source = std::fs::read_to_string(file)
                        .map_err(|e| format!("cannot read temp source: {e}"))?;
                    std::fs::write(tests.join("main.yev"), source)
                        .map_err(|e| format!("cannot write test source: {e}"))?;
                    std::fs::write(tests.join("main.expected"), expected.unwrap_or(""))
                        .map_err(|e| format!("cannot write expected output: {e}"))?;
                    let mut cmd = Command::new(&studio.yevc);
                    cmd.arg("test").arg(dir);
                    let result = run_process(cmd, None, CHECK_TIMEOUT)?;
                    Ok(result_json("test", &result, file))
                })
            }
            ("POST", Some("run")) => {
                self.with_source(request, |studio, file, stdin, _expected| {
                    let bin = file.with_file_name("program");
                    let mut build = Command::new(&studio.yevc);
                    build.arg("build").arg(file).arg("-o").arg(&bin);
                    let built = run_process(build, None, CHECK_TIMEOUT)?;
                    if built.exit != Some(0) || built.timed_out {
                        return Ok(result_json("build", &built, file));
                    }
                    let run = run_process(Command::new(&bin), stdin, RUN_TIMEOUT)?;
                    Ok(result_json("run", &run, file))
                })
            }
            _ => Response::error(
                404,
                "unknown Studio API route (GET /api/health, POST /api/check, \
                 POST /api/format, POST /api/build, POST /api/test, POST /api/run)",
            ),
        }
    }

    fn health(&self) -> Response {
        let mut cmd = Command::new(&self.yevc);
        cmd.arg("--version");
        match run_process(cmd, None, Duration::from_secs(2)) {
            Ok(result) if result.exit == Some(0) => Response::json(
                200,
                format!(
                    "{{\"ok\":true,\"service\":\"yev-studio\",\"yevc\":{},\"yevc_version\":{}}}\n",
                    json::quoted(&self.yevc.to_string_lossy()),
                    json::quoted(result.stdout.trim())
                ),
            ),
            _ => Response::json(
                503,
                format!(
                    "{{\"ok\":false,\"service\":\"yev-studio\",\"yevc\":{},\
                     \"error\":\"yevc not runnable; pass --yevc <path>\"}}\n",
                    json::quoted(&self.yevc.to_string_lossy())
                ),
            ),
        }
    }

    fn with_source<F>(&self, request: &Request, action: F) -> Response
    where
        F: FnOnce(&Studio, &Path, Option<&str>, Option<&str>) -> Result<String, String>,
    {
        let body = match std::str::from_utf8(&request.body) {
            Ok(b) => b,
            Err(_) => return Response::error(400, "request body is not UTF-8 JSON"),
        };
        let parsed = match json::parse(body) {
            Ok(p) => p,
            Err(e) => return Response::error(400, &format!("invalid JSON: {e}")),
        };
        let Some(source) = parsed.get("source").and_then(Json::as_str) else {
            return Response::error(400, "request has no \"source\" string");
        };
        if source.len() > MAX_SOURCE {
            return Response::error(
                413,
                &format!("source is over the {} KiB limit", MAX_SOURCE / 1024),
            );
        }
        let stdin = parsed.get("stdin").and_then(Json::as_str);
        let expected = parsed.get("expected").and_then(Json::as_str);
        if expected.is_some_and(|s| s.len() > MAX_STDIN) {
            return Response::error(
                413,
                &format!("expected output is over the {} KiB limit", MAX_STDIN / 1024),
            );
        }
        if stdin.is_some_and(|s| s.len() > MAX_STDIN) {
            return Response::error(
                413,
                &format!("stdin is over the {} KiB limit", MAX_STDIN / 1024),
            );
        }
        let temp = match TempDir::new() {
            Ok(t) => t,
            Err(e) => return Response::error(500, &e),
        };
        let file = temp.0.join("main.yev");
        if let Err(e) = std::fs::write(&file, source) {
            return Response::error(500, &format!("cannot write temp source: {e}"));
        }
        match action(self, &file, stdin, expected) {
            Ok(body) => Response::json(200, body),
            Err(e) => Response::error(500, &e),
        }
    }
}

/// Find the yevc binary: explicit flag, $YEVC, beside/above this
/// executable (workspace layout: studio/target/debug/yev-studio ->
/// ../../target/debug/yevc), ./target/debug/yevc, then PATH.
pub fn discover_yevc(explicit: Option<&Path>) -> PathBuf {
    if let Some(path) = explicit {
        return path.to_path_buf();
    }
    if let Ok(env) = std::env::var("YEVC") {
        if !env.is_empty() {
            return PathBuf::from(env);
        }
    }
    if let Ok(exe) = std::env::current_exe() {
        if let Some(dir) = exe.parent() {
            for candidate in [
                dir.join("yevc"),
                dir.join("../../target/debug/yevc"),
                dir.join("../../target/release/yevc"),
                dir.join("../target/debug/yevc"),
            ] {
                if candidate.is_file() {
                    return candidate;
                }
            }
        }
    }
    let local = PathBuf::from("target/debug/yevc");
    if local.is_file() {
        return local;
    }
    PathBuf::from("yevc")
}

pub const UI_HTML: &str = include_str!("ui.html");

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn diagnostics_parse_error_and_warning_lines() {
        let json = diagnostics_json(
            "ok: main.yev\n",
            "main.yev:3:11: error[E102]: type mismatch\n\
             main.yev:5:5: warning: unused variable `x`\n\
             not a diagnostic\n",
        );
        assert!(json.contains("\"line\":3"), "{json}");
        assert!(json.contains("\"column\":11"), "{json}");
        assert!(json.contains("\"code\":\"E102\""), "{json}");
        assert!(json.contains("\"severity\":\"warning\""), "{json}");
        assert_eq!(json.matches("\"file\"").count(), 2, "{json}");
    }

    #[test]
    fn clean_output_hides_temp_paths() {
        let file = Path::new("/tmp/yev-studio-1-2/main.yev");
        assert_eq!(
            clean_output("/tmp/yev-studio-1-2/main.yev:1:1: error", file),
            "main.yev:1:1: error"
        );
        assert_eq!(
            clean_output("FAIL /tmp/yev-studio-1-2/tests/main.yev", file),
            "FAIL main.yev"
        );
    }
}
