//! YEV Studio: a local web IDE served by `yev-studio serve`.
//! Edit in the browser, then check / format / run through the real
//! `yevc` binary — diagnostics and program output come from the
//! actual compiler and the actual built program, nothing is mocked.
//!
//! Security posture: this executes code the user typed, on purpose,
//! like any local IDE. It binds 127.0.0.1 by default, caps source and
//! output sizes, and kills runaway programs after a timeout. There
//! is no sandbox: do not expose it to a network you do not trust.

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
    if let Some(mut stdin) = child.stdin.take() {
        if let Some(data) = stdin_data {
            let _ = stdin.write_all(data.as_bytes());
        }
        // Dropping stdin closes it: programs reading input see EOF.
    }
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

/// Replace the temp file path in compiler output with `main.yev` so
/// diagnostics read like the editor buffer, not a temp location.
fn clean_output(text: &str, file: &Path) -> String {
    text.replace(&file.to_string_lossy().to_string(), "main.yev")
}

fn result_json(phase: &str, result: &ProcResult, file: &Path) -> String {
    format!(
        "{{\"ok\":{},\"phase\":{},\"exit\":{},\"timed_out\":{},\"truncated\":{},\
         \"stdout\":{},\"stderr\":{}}}\n",
        result.exit == Some(0) && !result.timed_out,
        json::quoted(phase),
        result
            .exit
            .map(|c| c.to_string())
            .unwrap_or_else(|| "null".into()),
        result.timed_out,
        result.truncated,
        json::quoted(&clean_output(&result.stdout, file)),
        json::quoted(&clean_output(&result.stderr, file))
    )
}

impl Studio {
    /// Route /api/... requests. `segments` starts with "api".
    pub fn handle_api(&self, request: &Request, segments: &[String]) -> Response {
        match (request.method.as_str(), segments.get(1).map(|s| s.as_str())) {
            ("GET" | "HEAD", Some("health")) => self.health(),
            ("POST", Some("check")) => self.with_source(request, |studio, file, _stdin| {
                let mut cmd = Command::new(&studio.yevc);
                cmd.arg("check").arg(file);
                let result = run_process(cmd, None, CHECK_TIMEOUT)?;
                Ok(result_json("check", &result, file))
            }),
            ("POST", Some("format")) => self.with_source(request, |studio, file, _stdin| {
                let mut cmd = Command::new(&studio.yevc);
                cmd.arg("fmt").arg(file);
                let result = run_process(cmd, None, CHECK_TIMEOUT)?;
                if result.exit == Some(0) {
                    Ok(format!(
                        "{{\"ok\":true,\"phase\":\"format\",\"formatted\":{},\"stderr\":{}}}\n",
                        json::quoted(&result.stdout),
                        json::quoted(&clean_output(&result.stderr, file))
                    ))
                } else {
                    Ok(result_json("format", &result, file))
                }
            }),
            ("POST", Some("run")) => self.with_source(request, |studio, file, stdin| {
                let bin = file.with_file_name("program");
                let mut build = Command::new(&studio.yevc);
                build.arg("build").arg(file).arg("-o").arg(&bin);
                let built = run_process(build, None, CHECK_TIMEOUT)?;
                if built.exit != Some(0) || built.timed_out {
                    return Ok(result_json("build", &built, file));
                }
                let run = run_process(Command::new(&bin), stdin, RUN_TIMEOUT)?;
                Ok(result_json("run", &run, file))
            }),
            _ => Response::error(
                404,
                "unknown Studio API route (GET /api/health, POST /api/check, \
                 POST /api/format, POST /api/run)",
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
        F: FnOnce(&Studio, &Path, Option<&str>) -> Result<String, String>,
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
        match action(self, &file, stdin) {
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
