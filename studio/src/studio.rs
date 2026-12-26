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
use std::collections::HashMap;
use std::io::{Read, Write};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

const MAX_SOURCE: usize = 256 * 1024;
const MAX_STDIN: usize = 64 * 1024;
const MAX_OUTPUT: usize = 256 * 1024;
const CHECK_TIMEOUT: Duration = Duration::from_secs(15);
const RUN_TIMEOUT: Duration = Duration::from_secs(5);

pub struct Studio {
    pub yevc: PathBuf,
    /// Running jobs by client-supplied id (`X-Yev-Job`
    /// header), for the stop button (batch 15): the flag
    /// is set by POST /api/stop and polled by the process
    /// runner, which kills the child. One thread serves
    /// each connection, so a stop request lands while the
    /// run request is still in flight.
    pub jobs: Arc<Mutex<HashMap<String, Arc<AtomicBool>>>>,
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
    stopped: bool,
}

thread_local! {
    /// Cancel flag of the job this connection thread is
    /// serving, if the client sent `X-Yev-Job`.
    static CURRENT_CANCEL: std::cell::RefCell<Option<Arc<AtomicBool>>> =
        const { std::cell::RefCell::new(None) };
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
    let cancel = CURRENT_CANCEL.with(|flag| flag.borrow().clone());
    let mut timed_out = false;
    let mut stopped = false;
    let status = loop {
        match child.try_wait() {
            Ok(Some(status)) => break Some(status),
            Ok(None) => {
                if cancel
                    .as_ref()
                    .is_some_and(|flag| flag.load(Ordering::SeqCst))
                {
                    stopped = true;
                    let _ = child.kill();
                    break child.wait().ok();
                }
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
        stopped,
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
            if let (Ok(line_no), Ok(col_no)) = (line_no.parse::<usize>(), col_no.parse::<usize>()) {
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
        "{{\"ok\":{},\"phase\":{},\"exit\":{},\"timed_out\":{},\"truncated\":{},\"stopped\":{},\
         \"stdout\":{},\"stderr\":{},\"diagnostics\":{}{}}}\n",
        result.exit == Some(0) && !result.timed_out && !result.stopped,
        json::quoted(phase),
        result
            .exit
            .map(|c| c.to_string())
            .unwrap_or_else(|| "null".into()),
        result.timed_out,
        result.truncated,
        result.stopped,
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
        // Stop-button job registration (batch 15): a
        // client that sends X-Yev-Job can stop the work
        // with POST /api/stop {"job": "<id>"} from another
        // connection while this request runs.
        let job_id = request
            .header("x-yev-job")
            .filter(|id| {
                !id.is_empty()
                    && id.len() <= 64
                    && id
                        .chars()
                        .all(|c| c.is_ascii_alphanumeric() || matches!(c, '-' | '_'))
            })
            .map(|id| id.to_string());
        let cancel = job_id.as_ref().map(|id| {
            let flag = Arc::new(AtomicBool::new(false));
            if let Ok(mut jobs) = self.jobs.lock() {
                jobs.entry(id.clone()).or_insert_with(|| flag.clone());
            }
            // A duplicate id shares the first flag, so a
            // stop hits the original job.
            self.jobs
                .lock()
                .ok()
                .and_then(|jobs| jobs.get(id).cloned())
                .unwrap_or(flag)
        });
        CURRENT_CANCEL.with(|slot| *slot.borrow_mut() = cancel);
        let response = self.handle_api_inner(request, segments);
        CURRENT_CANCEL.with(|slot| *slot.borrow_mut() = None);
        if let Some(id) = &job_id {
            if let Ok(mut jobs) = self.jobs.lock() {
                jobs.remove(id);
            }
        }
        response
    }

    fn handle_api_inner(&self, request: &Request, segments: &[String]) -> Response {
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
            ("POST", Some("stop")) => self.stop(request),
            ("GET" | "HEAD", Some("jobs")) => self.jobs_list(),
            ("POST", Some("build-plan")) => self.build_plan(request),
            ("POST", Some("design")) => self.design(request),
            ("POST", Some("designer")) => self.designer(request),
            ("POST", Some("debug")) => self.debug(request),
            ("POST", Some("profile")) => self.profile(request),
            ("POST", Some("project")) => self.project(request),
            ("POST", Some("packages")) => self.packages(request),
            ("POST", Some("preview")) => {
                self.with_source(request, |_studio, file, _stdin, _expected| {
                    let source = std::fs::read_to_string(file)
                        .map_err(|e| format!("cannot read temp source: {e}"))?;
                    Ok(preview_json(&source))
                })
            }
            _ => Response::error(
                404,
                "unknown Studio API route (GET /api/health, GET /api/jobs, POST /api/check, \
                 POST /api/format, POST /api/build, POST /api/test, POST /api/run, \
                 POST /api/stop, POST /api/build-plan, POST /api/design, POST /api/designer, \
                 POST /api/packages, POST /api/preview, POST /api/debug, \
                 POST /api/profile, POST /api/project)",
            ),
        }
    }

    /// Stop a running job by id (batch 15 stop button).
    /// Unknown or finished ids report stopped=false
    /// rather than an error: the program may have just
    /// finished on its own.
    fn stop(&self, request: &Request) -> Response {
        let body = match std::str::from_utf8(&request.body) {
            Ok(b) => b,
            Err(_) => return Response::error(400, "request body is not UTF-8 JSON"),
        };
        let parsed = match json::parse(body) {
            Ok(p) => p,
            Err(e) => return Response::error(400, &format!("invalid JSON: {e}")),
        };
        let Some(job) = parsed.get("job").and_then(Json::as_str) else {
            return Response::error(400, "stop needs {\"job\": \"<id>\"}");
        };
        let stopped = self
            .jobs
            .lock()
            .ok()
            .and_then(|jobs| jobs.get(job).cloned())
            .map(|flag| {
                flag.store(true, Ordering::SeqCst);
                true
            })
            .unwrap_or(false);
        Response::json(
            200,
            format!(
                "{{\"ok\":true,\"stopped\":{},\"job\":{}}}\n",
                stopped,
                json::quoted(job)
            ),
        )
    }

    fn jobs_list(&self) -> Response {
        let mut ids: Vec<String> = self
            .jobs
            .lock()
            .map(|jobs| jobs.keys().cloned().collect())
            .unwrap_or_default();
        ids.sort();
        let items = ids
            .iter()
            .map(|id| json::quoted(id))
            .collect::<Vec<_>>()
            .join(",");
        Response::json(200, format!("{{\"ok\":true,\"jobs\":[{}]}}\n", items))
    }

    /// Signing/build decision layer (batch 15): decide
    /// artifact, signing mode, steps and blockers from
    /// what signing material is present. Runs nothing
    /// and refuses secret fields (see build_plan.rs).
    fn build_plan(&self, request: &Request) -> Response {
        let body = match std::str::from_utf8(&request.body) {
            Ok(b) => b,
            Err(_) => return Response::error(400, "request body is not UTF-8 JSON"),
        };
        if body.len() > MAX_SOURCE {
            return Response::error(413, "build plan request is too large");
        }
        let parsed = match json::parse(body) {
            Ok(p) => p,
            Err(e) => return Response::error(400, &format!("invalid JSON: {e}")),
        };
        match crate::build_plan::decide(&parsed) {
            Ok(plan) => Response::json(200, plan),
            Err(e) => Response::error(400, &e),
        }
    }

    /// Visual designer: widget tree JSON -> YEV source.
    fn design(&self, request: &Request) -> Response {
        let body = match std::str::from_utf8(&request.body) {
            Ok(b) => b,
            Err(_) => return Response::error(400, "request body is not UTF-8 JSON"),
        };
        if body.len() > MAX_SOURCE {
            return Response::error(413, "design is too large");
        }
        let parsed = match json::parse(body) {
            Ok(p) => p,
            Err(e) => return Response::error(400, &format!("invalid JSON: {e}")),
        };
        match crate::designer::generate(&parsed) {
            Ok(code) => Response::json(
                200,
                format!(
                    "{{\"ok\":true,\"phase\":\"design\",\"source\":{}}}\n",
                    json::quoted(&code)
                ),
            ),
            Err(e) => Response::error(400, &e),
        }
    }

    /// Designer session decision layer: one validated
    /// operation (add/delete/set/move/reparent/resize/
    /// load/clear/undo/redo) against the nested widget
    /// tree the client carries, returning the canonical
    /// session (design + undo/redo history, for save/load),
    /// the live-preview flattening with absolute
    /// coordinates, and the generated YEV source. Stateless
    /// on the server; the same origin/token guard as every
    /// other POST route applies before routing.
    fn designer(&self, request: &Request) -> Response {
        let body = match std::str::from_utf8(&request.body) {
            Ok(b) => b,
            Err(_) => return Response::error(400, "request body is not UTF-8 JSON"),
        };
        if body.len() > MAX_SOURCE {
            return Response::error(413, "designer session is too large");
        }
        let parsed = match json::parse(body) {
            Ok(p) => p,
            Err(e) => return Response::error(400, &format!("invalid JSON: {e}")),
        };
        let mut session = match parsed.get("session") {
            Some(saved) if !matches!(saved, json::Json::Null) => {
                match crate::designer::Session::from_session_json(saved) {
                    Ok(session) => session,
                    Err(e) => return Response::error(400, &e),
                }
            }
            _ => match parsed.get("design") {
                Some(design) => match crate::designer::Session::from_design(design) {
                    Ok(session) => session,
                    Err(e) => return Response::error(400, &e),
                },
                None => crate::designer::Session::new(),
            },
        };
        if let Some(op) = parsed.get("op") {
            if let Err(e) = session.apply(op) {
                return Response::error(400, &e);
            }
        }
        let source = match session.source() {
            Ok(code) => code,
            Err(e) => return Response::error(400, &e),
        };
        Response::json(
            200,
            format!(
                "{{\"ok\":true,\"phase\":\"designer\",\"session\":{},\"design\":{},\"preview\":{},\"source\":{},\"can_undo\":{},\"can_redo\":{}}}\n",
                session.session_json(),
                crate::designer::design_json(session.width, session.height, &session.widgets),
                session.preview_json(),
                json::quoted(&source),
                session.can_undo(),
                session.can_redo()
            ),
        )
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

    /// Package/dependency viewer: parse the project's
    /// yev.toml manifest and yev.lock lockfile text and
    /// return the dependency table (name, version, source,
    /// license, checksum) the UI renders. Nothing is
    /// fetched; this is a view over files the user supplies.
    fn packages(&self, request: &Request) -> Response {
        let body = match std::str::from_utf8(&request.body) {
            Ok(b) => b,
            Err(_) => return Response::error(400, "request body is not UTF-8 JSON"),
        };
        let parsed = match json::parse(body) {
            Ok(p) => p,
            Err(e) => return Response::error(400, &format!("invalid JSON: {e}")),
        };
        let manifest = parsed.get("manifest").and_then(Json::as_str).unwrap_or("");
        let lock = parsed.get("lock").and_then(Json::as_str).unwrap_or("");
        if manifest.len() > MAX_SOURCE || lock.len() > MAX_SOURCE {
            return Response::error(413, "manifest/lock text is over the size limit");
        }
        if manifest.is_empty() && lock.is_empty() {
            return Response::error(
                400,
                "request needs \"manifest\" (yev.toml) and/or \"lock\" (yev.lock) text",
            );
        }
        Response::json(200, packages_json(manifest, lock))
    }

    /// Debugger panel backend: run the real `yevc debug` with a
    /// scripted command list (breakpoints as line numbers or
    /// function names) and return its transcript. Commands are
    /// capped and each is one REPL line, so a session is
    /// bounded and reproducible; EOF in the REPL runs the
    /// program to completion instead of hanging.
    fn debug(&self, request: &Request) -> Response {
        let parsed = match parse_body(request) {
            Ok(p) => p,
            Err(response) => return response,
        };
        let commands = string_list(parsed.get("commands"), 200);
        let breakpoints = string_list(parsed.get("breakpoints"), 64);
        self.with_source(request, |studio, file, _stdin, _expected| {
            let mut cmd = Command::new(&studio.yevc);
            cmd.arg("debug").arg(file);
            for bp in &breakpoints {
                cmd.arg("--break").arg(bp);
            }
            let script = commands.join("\n") + "\n";
            let result = run_process(cmd, Some(&script), CHECK_TIMEOUT)?;
            Ok(result_json("debug", &result, file))
        })
    }

    /// Performance panel backend: `yevc profile --json` over the
    /// buffer; the parsed profile is embedded when the compiler
    /// produced one, so the UI can chart call counts/times.
    fn profile(&self, request: &Request) -> Response {
        self.with_source(request, |studio, file, _stdin, _expected| {
            let mut cmd = Command::new(&studio.yevc);
            cmd.arg("profile").arg("--json").arg(file);
            let result = run_process(cmd, None, CHECK_TIMEOUT)?;
            let profile = result.stdout.trim();
            let embedded = if profile.starts_with('{') && profile.ends_with('}') {
                profile.to_string()
            } else {
                "null".to_string()
            };
            Ok(result_json_extra(
                "profile",
                &result,
                file,
                &format!(",\"profile\":{embedded}"),
            ))
        })
    }

    /// Multi-file project editing: the whole file set is
    /// written to a temp project (names validated: relative
    /// .yev paths, no traversal) and the chosen action runs
    /// against the main file, so imports between buffers work
    /// exactly as on disk.
    fn project(&self, request: &Request) -> Response {
        let parsed = match parse_body(request) {
            Ok(p) => p,
            Err(response) => return response,
        };
        let action = parsed.get("action").and_then(Json::as_str).unwrap_or("run");
        if !matches!(action, "run" | "check" | "build" | "debug" | "profile") {
            return Response::error(400, "project action must be run|check|build|debug|profile");
        }
        let main = parsed
            .get("main")
            .and_then(Json::as_str)
            .unwrap_or("main.yev")
            .to_string();
        let Some(Json::Obj(files)) = parsed.get("files") else {
            return Response::error(400, "request needs a \"files\" object of name -> source");
        };
        if files.is_empty() || files.len() > 32 {
            return Response::error(400, "project must have 1..32 files");
        }
        let mut total = 0usize;
        for (name, source) in files {
            if !valid_project_path(name) {
                return Response::error(400, &format!("invalid project file name: {name}"));
            }
            let Some(source) = source.as_str() else {
                return Response::error(400, &format!("file {name} has no source string"));
            };
            total += source.len();
            if total > MAX_SOURCE {
                return Response::error(413, "project sources are over the size limit");
            }
        }
        if !files.iter().any(|(name, _)| name == &main) {
            return Response::error(400, &format!("main file {main} is not in the project"));
        }
        let stdin = parsed
            .get("stdin")
            .and_then(Json::as_str)
            .map(|s| s.to_string());
        let commands = string_list(parsed.get("commands"), 200);
        let breakpoints = string_list(parsed.get("breakpoints"), 64);
        let temp = match TempDir::new() {
            Ok(t) => t,
            Err(e) => return Response::error(500, &e),
        };
        for (name, source) in files {
            let path = temp.0.join(name);
            if let Some(parent) = path.parent() {
                if let Err(e) = std::fs::create_dir_all(parent) {
                    return Response::error(500, &format!("cannot create project dir: {e}"));
                }
            }
            if let Err(e) = std::fs::write(&path, source.as_str().unwrap_or("")) {
                return Response::error(500, &format!("cannot write project file: {e}"));
            }
        }
        let file = temp.0.join(&main);
        let outcome: Result<String, String> = (|| match action {
            "check" => {
                let mut cmd = Command::new(&self.yevc);
                cmd.arg("check").arg(&file);
                let result = run_process(cmd, None, CHECK_TIMEOUT)?;
                Ok(result_json("check", &result, &file))
            }
            "build" => {
                let bin = temp.0.join("program");
                let mut cmd = Command::new(&self.yevc);
                cmd.arg("build").arg(&file).arg("-o").arg(&bin);
                let result = run_process(cmd, None, CHECK_TIMEOUT)?;
                let size = std::fs::metadata(&bin).map(|m| m.len()).unwrap_or(0);
                Ok(result_json_extra(
                    "build",
                    &result,
                    &file,
                    &format!(",\"binary_size\":{size}"),
                ))
            }
            "debug" => {
                let mut cmd = Command::new(&self.yevc);
                cmd.arg("debug").arg(&file);
                for bp in &breakpoints {
                    cmd.arg("--break").arg(bp);
                }
                let script = commands.join("\n") + "\n";
                let result = run_process(cmd, Some(&script), CHECK_TIMEOUT)?;
                Ok(result_json("debug", &result, &file))
            }
            "profile" => {
                let mut cmd = Command::new(&self.yevc);
                cmd.arg("profile").arg("--json").arg(&file);
                let result = run_process(cmd, None, CHECK_TIMEOUT)?;
                let profile = result.stdout.trim();
                let embedded = if profile.starts_with('{') && profile.ends_with('}') {
                    profile.to_string()
                } else {
                    "null".to_string()
                };
                Ok(result_json_extra(
                    "profile",
                    &result,
                    &file,
                    &format!(",\"profile\":{embedded}"),
                ))
            }
            _ => {
                let bin = temp.0.join("program");
                let mut build = Command::new(&self.yevc);
                build.arg("build").arg(&file).arg("-o").arg(&bin);
                let built = run_process(build, None, CHECK_TIMEOUT)?;
                if built.exit != Some(0) || built.timed_out {
                    return Ok(result_json("build", &built, &file));
                }
                let run = run_process(Command::new(&bin), stdin.as_deref(), RUN_TIMEOUT)?;
                Ok(result_json("run", &run, &file))
            }
        })();
        match outcome {
            Ok(body) => Response::json(200, body),
            Err(e) => Response::error(500, &e),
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

fn parse_body(request: &Request) -> Result<Json, Response> {
    let body = std::str::from_utf8(&request.body)
        .map_err(|_| Response::error(400, "request body is not UTF-8 JSON"))?;
    if body.len() > MAX_SOURCE + MAX_STDIN {
        return Err(Response::error(413, "request body is over the size limit"));
    }
    json::parse(body).map_err(|e| Response::error(400, &format!("invalid JSON: {e}")))
}

/// Bounded list of short strings from a JSON array field.
fn string_list(value: Option<&Json>, cap: usize) -> Vec<String> {
    let mut out = Vec::new();
    if let Some(Json::Arr(items)) = value {
        for item in items.iter().take(cap) {
            if let Some(text) = item.as_str() {
                if text.len() <= 512 && !text.contains('\n') {
                    out.push(text.to_string());
                }
            } else if let Json::Num(n) = item {
                out.push(format!("{}", *n as i64));
            }
        }
    }
    out
}

/// A project file name must stay inside the temp project:
/// relative, .yev, no empty/dot/dotdot components, shallow.
fn valid_project_path(name: &str) -> bool {
    if name.is_empty() || name.len() > 128 || name.starts_with('/') || name.contains('\\') {
        return false;
    }
    if !name.ends_with(".yev") {
        return false;
    }
    let parts: Vec<&str> = name.split('/').collect();
    if parts.len() > 4 {
        return false;
    }
    parts.iter().all(|part| {
        !part.is_empty()
            && *part != "."
            && *part != ".."
            && part
                .chars()
                .all(|c| c.is_alphanumeric() || matches!(c, '_' | '-' | '.'))
    })
}

#[derive(Default, Clone)]
struct PackageRow {
    name: String,
    version: String,
    source: String,
    license: String,
    checksum: String,
    signer: String,
    /// direct | dev | target | transitive | member
    kind: String,
    direct: bool,
    locked: bool,
}

fn toml_string_value(raw: &str) -> String {
    let raw = raw.trim().trim_end_matches(',');
    if let Some(rest) = raw.strip_prefix('"') {
        if let Some(end) = rest.find('"') {
            return rest[..end].to_string();
        }
    }
    raw.trim_matches('"').to_string()
}

/// Extract `key = "value"` (or key = value) from one TOML
/// line or inline table fragment.
fn toml_field(text: &str, key: &str) -> Option<String> {
    for part in text.split(',') {
        let part = part.trim().trim_start_matches('{').trim_end_matches('}');
        if let Some((k, v)) = part.split_once('=') {
            if k.trim() == key {
                return Some(toml_string_value(v));
            }
        }
    }
    None
}

/// Package table for the Studio viewer (closure15 decision):
/// the lockfile side parses the real `yev.lock` v2 format
/// `yevc` writes (`dependency = "name version hash"`,
/// `dependency-sha256` / `dependency-signer` pins keyed by
/// name or `name@version` when a name resolves at several
/// versions, workspace `member = "name version"` lines) —
/// before this it only understood `[[package]]` blocks, a
/// format yevc never writes, so a real lockfile showed zero
/// packages. `[[package]]` blocks are still accepted.
/// Manifest rows are requirements ([dependencies],
/// [dev-dependencies], [target.*.dependencies]); when a
/// lockfile is supplied the resolved lock rows are the
/// table (one row per name+version, so multi-version graphs
/// stay visible), annotated with the manifest kind, plus
/// any manifest requirement the lock does not cover
/// (`locked:false`). Nothing is fetched or verified here;
/// integrity checking stays with `yevc build`/`doctor`.
fn packages_json(manifest: &str, lock: &str) -> String {
    let mut manifest_rows: Vec<PackageRow> = Vec::new();
    let mut section_kind = "";
    for line in manifest.lines() {
        let line = line.trim();
        if line.starts_with('[') {
            section_kind = if line == "[dependencies]" {
                "direct"
            } else if line == "[dev-dependencies]" {
                "dev"
            } else if line.starts_with("[target.") && line.ends_with(".dependencies]") {
                "target"
            } else if line.starts_with("[target.") && line.ends_with(".dev-dependencies]") {
                "target"
            } else {
                ""
            };
            continue;
        }
        if section_kind.is_empty() || line.is_empty() || line.starts_with('#') {
            continue;
        }
        if let Some((name, value)) = line.split_once('=') {
            let name = name.trim().trim_matches('"').to_string();
            if name.is_empty() {
                continue;
            }
            let version = toml_field(value, "version").unwrap_or_else(|| toml_string_value(value));
            manifest_rows.push(PackageRow {
                name,
                version,
                source: toml_field(value, "source")
                    .or_else(|| toml_field(value, "path"))
                    .unwrap_or_default(),
                license: toml_field(value, "license").unwrap_or_default(),
                kind: section_kind.to_string(),
                direct: section_kind == "direct",
                ..Default::default()
            });
        }
    }

    // Lockfile rows: real v2 lines plus [[package]] compat.
    let mut lock_rows: Vec<PackageRow> = Vec::new();
    let mut diagnostics: Vec<String> = Vec::new();
    let mut current: Option<PackageRow> = None;
    let flush = |current: &mut Option<PackageRow>, rows: &mut Vec<PackageRow>| {
        if let Some(row) = current.take() {
            if !row.name.is_empty() {
                rows.push(row);
            }
        }
    };
    for line in lock.lines() {
        let line = line.trim();
        if line == "[[package]]" {
            flush(&mut current, &mut lock_rows);
            current = Some(PackageRow {
                kind: "transitive".to_string(),
                locked: true,
                ..Default::default()
            });
            continue;
        }
        if line.starts_with('[') {
            flush(&mut current, &mut lock_rows);
            continue;
        }
        let Some((key, value)) = line.split_once('=') else {
            continue;
        };
        let key = key.trim();
        let value = toml_string_value(value);
        if let Some(row) = current.as_mut() {
            match key {
                "name" => row.name = value,
                "version" => row.version = value,
                "source" => row.source = value,
                "license" => row.license = value,
                "checksum" | "sha256" => row.checksum = value,
                "signer" => row.signer = value,
                _ => {}
            }
            continue;
        }
        match key {
            "lock-version" if value != "2" && value != "1" => {
                diagnostics.push(format!("unsupported lock-version {value}"));
            }
            "member" => {
                let mut parts = value.split_whitespace();
                if let (Some(name), Some(version)) = (parts.next(), parts.next()) {
                    lock_rows.push(PackageRow {
                        name: name.to_string(),
                        version: version.to_string(),
                        kind: "member".to_string(),
                        locked: true,
                        ..Default::default()
                    });
                }
            }
            "dependency" => {
                let mut parts = value.split_whitespace();
                if let (Some(name), Some(version)) = (parts.next(), parts.next()) {
                    lock_rows.push(PackageRow {
                        name: name.to_string(),
                        version: version.to_string(),
                        kind: "transitive".to_string(),
                        locked: true,
                        ..Default::default()
                    });
                } else {
                    diagnostics.push(format!("malformed dependency pin: {value}"));
                }
            }
            "dependency-sha256" | "dependency-signer" => {
                let mut parts = value.splitn(2, char::is_whitespace);
                if let (Some(pin_key), Some(pin_value)) = (parts.next(), parts.next()) {
                    let pin_value = pin_value.trim().to_string();
                    // Pin key is `name`, or `name@version`
                    // when the name resolves at several
                    // versions; a bare name pin applies to
                    // the (single) row of that name.
                    let (pin_name, pin_version) = match pin_key.rsplit_once('@') {
                        Some((n, v)) if !v.is_empty() => (n, Some(v)),
                        _ => (pin_key, None),
                    };
                    for row in lock_rows.iter_mut().filter(|r| {
                        r.name == pin_name && pin_version.is_none_or(|v| v == r.version)
                    }) {
                        if key == "dependency-sha256" {
                            row.checksum = pin_value.clone();
                        } else {
                            row.signer = pin_value.clone();
                        }
                    }
                }
            }
            _ => {}
        }
    }
    flush(&mut current, &mut lock_rows);
    if !lock.trim().is_empty() && lock_rows.is_empty() {
        diagnostics.push("no packages parsed from lockfile text".to_string());
    }

    let mut rows: Vec<PackageRow> = Vec::new();
    if lock_rows.is_empty() {
        rows = manifest_rows;
    } else {
        for mut row in lock_rows {
            if let Some(req) = manifest_rows.iter().find(|r| r.name == row.name) {
                row.kind = req.kind.clone();
                row.direct = req.direct;
                if row.license.is_empty() {
                    row.license = req.license.clone();
                }
                if row.source.is_empty() {
                    row.source = req.source.clone();
                }
            }
            rows.push(row);
        }
        // Requirements the lock does not cover stay visible,
        // marked unlocked, instead of silently vanishing.
        for req in manifest_rows {
            if !rows.iter().any(|r| r.name == req.name) {
                rows.push(req);
            }
        }
    }
    rows.sort_by(|a, b| a.name.cmp(&b.name).then(a.version.cmp(&b.version)));
    let items: Vec<String> = rows
        .iter()
        .map(|r| {
            format!(
                "{{\"name\":{},\"version\":{},\"source\":{},\"license\":{},\"checksum\":{},\"signer\":{},\"kind\":{},\"direct\":{},\"locked\":{}}}",
                json::quoted(&r.name),
                json::quoted(&r.version),
                json::quoted(&r.source),
                json::quoted(&r.license),
                json::quoted(&r.checksum),
                json::quoted(&r.signer),
                json::quoted(&r.kind),
                r.direct,
                r.locked
            )
        })
        .collect();
    let diags: Vec<String> = diagnostics.iter().map(|d| json::quoted(d)).collect();
    format!(
        "{{\"ok\":true,\"phase\":\"packages\",\"packages\":[{}],\"diagnostics\":[{}]}}\n",
        items.join(","),
        diags.join(",")
    )
}

/// Visual preview model: the ui_add_* widget declarations
/// in the source with literal geometry/text, which the UI
/// renders as boxes. Non-literal arguments are reported as
/// dynamic (null) instead of being guessed.
fn preview_json(source: &str) -> String {
    const KINDS: &[(&str, &str)] = &[
        ("ui_add_panel", "panel"),
        ("ui_add_label", "label"),
        ("ui_add_button", "button"),
        ("ui_add_checkbox", "checkbox"),
        ("ui_add_slider", "slider"),
        ("ui_add_progress", "progress"),
        ("ui_add_textfield", "textfield"),
    ];
    let mut widgets: Vec<String> = Vec::new();
    for (line_no, line) in source.lines().enumerate() {
        for (func, kind) in KINDS {
            let Some(at) = line.find(func) else { continue };
            let rest = &line[at + func.len()..];
            let Some(open) = rest.find('(') else { continue };
            let args_text = &rest[open + 1..];
            // Split top-level commas (strings may hold commas).
            let mut args: Vec<String> = Vec::new();
            let mut depth = 0i32;
            let mut in_string = false;
            let mut current = String::new();
            for c in args_text.chars() {
                match c {
                    '"' => {
                        in_string = !in_string;
                        current.push(c);
                    }
                    '(' | '[' if !in_string => {
                        depth += 1;
                        current.push(c);
                    }
                    ')' if !in_string && depth == 0 => break,
                    ')' | ']' if !in_string => {
                        depth -= 1;
                        current.push(c);
                    }
                    ',' if !in_string && depth == 0 => {
                        args.push(current.trim().to_string());
                        current = String::new();
                    }
                    _ => current.push(c),
                }
            }
            if !current.trim().is_empty() {
                args.push(current.trim().to_string());
            }
            // ui_add_*(app, x, y, w, h, ...) -- geometry is
            // args[1..5]; text is the first string literal.
            let num = |idx: usize| -> String {
                args.get(idx)
                    .and_then(|a| a.parse::<i64>().ok())
                    .map(|n| n.to_string())
                    .unwrap_or_else(|| "null".to_string())
            };
            let text = args
                .iter()
                .find(|a| a.starts_with('"'))
                .map(|a| a.trim_matches('"').to_string())
                .unwrap_or_default();
            widgets.push(format!(
                "{{\"kind\":{},\"x\":{},\"y\":{},\"w\":{},\"h\":{},\"text\":{},\"line\":{}}}",
                json::quoted(kind),
                num(1),
                num(2),
                num(3),
                num(4),
                json::quoted(&text),
                line_no + 1
            ));
        }
    }
    format!(
        "{{\"ok\":true,\"phase\":\"preview\",\"widgets\":[{}],\"diagnostics\":[]}}\n",
        widgets.join(",")
    )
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
    fn packages_parse_real_lockfile_v2() {
        // Closure15: a real yev.lock (multi-version name,
        // sha256/signer pins keyed name@version, workspace
        // member) plus manifest kinds. Before this the
        // viewer only understood [[package]] blocks and a
        // real lockfile showed zero packages.
        let manifest = "[package]\nname = \"app\"\n\n[dependencies]\n\
                        core = \"^1.0.0\"\n\n[dev-dependencies]\n\
                        testkit = \"^2.0.0\"\n";
        let lock = "# yev.lock - generated by yevc\nlock-version = \"2\"\n\
                    name = \"app\"\nversion = \"0.1.0\"\n\
                    member = \"app 0.1.0\"\n\
                    dependency = \"core 1.2.0 aaaa\"\n\
                    dependency-sha256 = \"core@1.2.0 deadbeefcafe\"\n\
                    dependency-signer = \"core@1.2.0 signerkey\"\n\
                    dependency = \"core 2.0.0 bbbb\"\n\
                    dependency-sha256 = \"core@2.0.0 feedface\"\n\
                    dependency = \"util 0.3.0 cccc\"\n\
                    dependency-sha256 = \"util 0123456789\"\n";
        let json = packages_json(manifest, lock);
        assert_eq!(json.matches("\"name\":").count(), 5, "{json}");
        assert!(json.contains("\"version\":\"1.2.0\""), "{json}");
        assert!(json.contains("\"version\":\"2.0.0\""), "{json}");
        assert!(json.contains("\"checksum\":\"deadbeefcafe\""), "{json}");
        assert!(json.contains("\"checksum\":\"feedface\""), "{json}");
        assert!(json.contains("\"signer\":\"signerkey\""), "{json}");
        assert!(json.contains("\"kind\":\"direct\""), "{json}");
        assert!(json.contains("\"kind\":\"transitive\""), "{json}");
        assert!(json.contains("\"kind\":\"member\""), "{json}");
        // testkit is required but not locked: visible, unlocked.
        assert!(json.contains("\"name\":\"testkit\""), "{json}");
        assert!(json.contains("\"kind\":\"dev\""), "{json}");
        assert!(json.contains("\"locked\":false"), "{json}");
        // Garbage lock text is a diagnostic, not silent zero.
        let bad = packages_json("", "hello\n");
        assert!(bad.contains("no packages parsed"), "{bad}");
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
