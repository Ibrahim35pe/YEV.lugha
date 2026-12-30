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
use crate::local_registry::{self, TlsRegistry};
use crate::tools_client::{DapSession, LspSession};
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
    /// Local registry directory shared with the /packages HTTP
    /// registry; `None` when started with --no-registry. The
    /// Studio registry panel searches/publishes/yanks against
    /// this same directory through the compiler's own commands.
    pub registry_dir: Option<PathBuf>,
    /// Persistent `yevc lsp` session for definition / references
    /// / rename / hover / diagnostics / completion. Spawned
    /// lazily on first use, respawned once if it dies.
    pub lsp: Mutex<Option<LspSession>>,
    /// Persistent `yevc dap` session: the debuggee stays paused
    /// between API calls (no replay).
    pub dap: Mutex<Option<DapSession>>,
    /// Running `yevc registry serve` TLS child, when started
    /// from the registry panel (loopback, local/self-signed or
    /// operator cert; never a claimed public registry).
    pub tls_registry: Mutex<Option<TlsRegistry>>,
}

impl Studio {
    pub fn new(yevc: PathBuf, token: Option<String>, registry_dir: Option<PathBuf>) -> Studio {
        Studio {
            yevc,
            jobs: Arc::new(Mutex::new(HashMap::new())),
            token,
            registry_dir,
            lsp: Mutex::new(None),
            dap: Mutex::new(None),
            tls_registry: Mutex::new(None),
        }
    }

    fn std_dir(&self) -> PathBuf {
        // std/ sits beside the compiler tree: yevc is
        // <root>/target/debug/yevc, so root = three levels up;
        // fall back to ./std from the working directory.
        let mut std_dir = PathBuf::from("std");
        if let Some(root) = self
            .yevc
            .parent()
            .and_then(|d| d.parent())
            .and_then(|d| d.parent())
        {
            let candidate = root.join("std");
            if candidate.is_dir() {
                std_dir = candidate;
            }
        }
        std_dir
    }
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

fn kill_child_tree(child: &mut Child) {
    #[cfg(unix)]
    {
        let pid = child.id() as i32;
        if pid > 1 {
            // Negative pid targets the child's process group.
            unsafe {
                libc_kill(-pid, 9);
            }
        }
    }
    let _ = child.kill();
}

#[cfg(unix)]
unsafe fn libc_kill(pid: i32, signal: i32) -> i32 {
    extern "C" {
        fn kill(pid: i32, signal: i32) -> i32;
    }
    kill(pid, signal)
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
    #[cfg(unix)]
    {
        use std::os::unix::process::CommandExt;
        // Own process group so timeout/stop kills grandchildren
        // too; otherwise a grandchild inheriting stdout keeps
        // the reader threads (and this request) hanging.
        command.process_group(0);
    }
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
                    kill_child_tree(&mut child);
                    break child.wait().ok();
                }
                if Instant::now() >= deadline {
                    timed_out = true;
                    kill_child_tree(&mut child);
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
        // Exclusive create_dir (never create_dir_all): a symlink
        // planted at a predictable temp path must not redirect
        // writes, and Drop must never delete through a link.
        for _ in 0..64 {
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
            match std::fs::create_dir(&dir) {
                Ok(()) => return Ok(TempDir(dir)),
                Err(e) if e.kind() == std::io::ErrorKind::AlreadyExists => continue,
                Err(e) => {
                    return Err(format!(
                        "cannot create temp dir {}: {e}",
                        dir.display()
                    ))
                }
            }
        }
        Err("cannot create a unique temp dir".into())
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
            if !presented.is_some_and(|given| crate::hash::token_eq(given, token)) {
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
            ("GET" | "HEAD", Some("demo-app")) => Response::json(
                200,
                format!(
                    "{{\"ok\":true,\"name\":\"nabdh.yev\",\"source\":{}}}\n",
                    json::quoted(DEMO_APP_SOURCE)
                ),
            ),
            ("GET" | "HEAD", Some("demo-app-2")) => Response::json(
                200,
                format!(
                    "{{\"ok\":true,\"name\":\"souqna.yev\",\"source\":{}}}\n",
                    json::quoted(DEMO_APP2_SOURCE)
                ),
            ),
            ("GET" | "HEAD", Some("demo-media")) => Response::json(
                200,
                format!(
                    "{{\"ok\":true,\"name\":\"media.yev\",\"source\":{}}}\n",
                    json::quoted(DEMO_MEDIA_SOURCE)
                ),
            ),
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
                    // println-terminated stdout ends with a newline;
                    // a user typing the expected text without one
                    // still means that line.
                    let expected = expected.unwrap_or("");
                    let expected = if !expected.is_empty() && !expected.ends_with('\n') {
                        format!("{expected}\n")
                    } else {
                        expected.to_string()
                    };
                    std::fs::write(tests.join("main.expected"), expected)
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
            ("GET" | "HEAD", Some("media")) => self.media_file(segments),
            ("POST", Some("preview")) => {
                self.with_source(request, |studio, file, _stdin, _expected| {
                    let source = std::fs::read_to_string(file)
                        .map_err(|e| format!("cannot read temp source: {e}"))?;
                    // Computed preview: widget texts may carry
                    // {key} placeholders. When they do, build and
                    // run the real program and read its
                    // `preview:key=value` lines, so the phone
                    // shows values computed from the app's data,
                    // not only literals. Failure is reported
                    // honestly in computed_error; literals still
                    // render.
                    let mut computed: Vec<(String, String)> = Vec::new();
                    let mut computed_error = String::new();
                    if source.contains('{') && source.contains("preview:") {
                        let bin = file.with_file_name("preview-program");
                        let mut build = Command::new(&studio.yevc);
                        build.arg("build").arg(file).arg("-o").arg(&bin);
                        match run_process(build, None, CHECK_TIMEOUT) {
                            Ok(built) if built.exit == Some(0) && !built.timed_out => {
                                match run_process(Command::new(&bin), None, RUN_TIMEOUT) {
                                    Ok(run) if run.exit == Some(0) && !run.timed_out => {
                                        for line in run.stdout.lines() {
                                            if let Some(rest) = line.strip_prefix("preview:") {
                                                if let Some((k, v)) = rest.split_once('=') {
                                                    computed.push((k.trim().to_string(), v.trim().to_string()));
                                                }
                                            }
                                        }
                                        if computed.is_empty() {
                                            computed_error = "program printed no preview:key=value lines".into();
                                        }
                                    }
                                    Ok(run) => {
                                        computed_error = format!("preview run failed (exit {:?}): {}", run.exit, clean_output(&run.stderr, file).trim());
                                    }
                                    Err(e) => computed_error = e,
                                }
                            }
                            Ok(built) => {
                                computed_error = format!("preview build failed: {}", clean_output(&built.stderr, file).trim());
                            }
                            Err(e) => computed_error = e,
                        }
                    }
                    Ok(preview_json_computed(&source, &computed, &computed_error))
                })
            }
            ("POST", Some("registry")) => self.registry(request),
            ("POST", Some("lsp")) => self.lsp(request),
            ("POST", Some("dap")) => self.dap(request),
            ("POST", Some("build-apk")) => self.build_apk(request),
            _ => Response::error(
                404,
                "unknown Studio API route (GET /api/health, GET /api/jobs, POST /api/check, \
                 POST /api/format, POST /api/build, POST /api/test, POST /api/run, \
                 POST /api/stop, POST /api/build-plan, POST /api/design, POST /api/designer, \
                 POST /api/packages, POST /api/preview, POST /api/debug, POST /api/lsp, \
                 POST /api/dap, POST /api/registry, POST /api/build-apk, \
                 POST /api/profile, POST /api/project)",
            ),
        }
    }

    /// Serve a real media file for the live preview
    /// (GET /api/media/<relative path>). Only image/video
    /// files under the Studio working directory are served;
    /// canonicalization keeps `..` and symlinks inside it.
    fn media_file(&self, segments: &[String]) -> Response {
        let rel: PathBuf = segments[2..].iter().collect();
        let ext = rel
            .extension()
            .and_then(|e| e.to_str())
            .unwrap_or("")
            .to_ascii_lowercase();
        let content_type = match ext.as_str() {
            "jpg" | "jpeg" => "image/jpeg",
            "png" => "image/png",
            "webp" => "image/webp",
            "gif" => "image/gif",
            "mp4" => "video/mp4",
            "webm" => "video/webm",
            "mov" => "video/quicktime",
            _ => return Response::error(415, "only image/video files are served to the preview"),
        };
        let Ok(cwd) = std::env::current_dir() else {
            return Response::error(500, "no working directory");
        };
        let (Ok(root), Ok(path)) = (cwd.canonicalize(), cwd.join(&rel).canonicalize()) else {
            return Response::error(404, "media file not found");
        };
        if !path.starts_with(&root) || !path.is_file() {
            return Response::error(403, "media path is outside the Studio working directory");
        }
        match std::fs::metadata(&path) {
            Ok(m) if m.len() > 64 * 1024 * 1024 => {
                return Response::error(413, "media file is larger than 64 MiB");
            }
            Ok(_) => {}
            Err(_) => return Response::error(404, "media file not found"),
        }
        match std::fs::read(&path) {
            Ok(bytes) => Response::text(200, content_type, bytes),
            Err(e) => Response::error(500, &format!("cannot read media file: {e}")),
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
        // A null/absent op is a snapshot request (open the
        // designer / generate source), not an operation.
        if let Some(op) = parsed.get("op").filter(|op| !matches!(op, json::Json::Null)) {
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
            Ok(result) if result.exit == Some(0) => {
                let lsp_running = self
                    .lsp
                    .lock()
                    .map(|mut g| g.as_mut().map(|s| s.alive()).unwrap_or(false))
                    .unwrap_or(false);
                let dap_state = self
                    .dap
                    .lock()
                    .map(|g| {
                        g.as_ref()
                            .map(|s| s.state.clone())
                            .unwrap_or_else(|| "none".into())
                    })
                    .unwrap_or_else(|_| "unknown".into());
                let body = Json::obj(vec![
                    ("ok", Json::Bool(true)),
                    ("service", Json::str("yev-studio")),
                    ("yevc", Json::str(self.yevc.to_string_lossy().to_string())),
                    ("yevc_version", Json::str(result.stdout.trim().to_string())),
                    ("lsp", Json::obj(vec![
                        ("command", Json::str("yevc lsp")),
                        ("running", Json::Bool(lsp_running)),
                    ])),
                    ("dap", Json::obj(vec![
                        ("command", Json::str("yevc dap")),
                        ("state", Json::str(dap_state)),
                    ])),
                    (
                        "registry_dir",
                        self.registry_dir
                            .as_ref()
                            .map(|d| Json::str(d.to_string_lossy().to_string()))
                            .unwrap_or(Json::Null),
                    ),
                    ("registry_tls", self.tls_status_json()),
                ]);
                Response::json(200, json::stringify(&body) + "\n")
            }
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
    /// fetched — that stays by design; this is a view over
    /// files the user supplies. Closure22: the request may
    /// also carry `"verify": [...]` package bundles the
    /// user supplies (name/version/entry, the package's
    /// own manifest text, its files as `content` or
    /// `content_base64`, and optionally the Ed25519
    /// `signature` hex); each bundle is checked against
    /// the lockfile's sha256/signer pins and the row
    /// gains an `integrity` verdict. Verification never
    /// fetches: no bundle, no verdict beyond
    /// `not-provided`.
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
        let verify = match parse_verify_bundles(&parsed) {
            Ok(v) => v,
            Err(e) => return Response::error(400, &e),
        };
        if manifest.is_empty() && lock.is_empty() && verify.is_empty() {
            return Response::error(
                400,
                "request needs \"manifest\" (yev.toml) and/or \"lock\" (yev.lock) text",
            );
        }
        Response::json(200, packages_json_verify(manifest, lock, &verify))
    }

    /// Scripted REPL panel backend (the typed-commands box):
    /// run the real `yevc debug` with a command list and return
    /// its transcript. The visual debugger is the persistent
    /// DAP session in `dap()` above; this endpoint stays for
    /// users who type REPL commands directly.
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


    /// Language-server panel backend: every query goes to the
    /// persistent real `yevc lsp` session (definition,
    /// references, rename, hover, diagnostics, completion,
    /// document symbols, signature help, formatting). Positions
    /// are LSP positions (0-based line, UTF-16 character). The
    /// response carries the raw LSP result plus diagnostics
    /// normalized to the UI shape, from publishDiagnostics and,
    /// for the diagnostics action, the pull report.
    fn lsp(&self, request: &Request) -> Response {
        let parsed = match parse_body(request) {
            Ok(p) => p,
            Err(response) => return response,
        };
        let Some(source) = parsed.get("source").and_then(Json::as_str) else {
            return Response::error(400, "lsp request needs a \"source\" string");
        };
        if source.len() > MAX_SOURCE {
            return Response::error(413, "source is over the size limit");
        }
        let action = parsed
            .get("action")
            .and_then(Json::as_str)
            .unwrap_or("diagnostics")
            .to_string();
        let line = parsed.get("line").and_then(Json::as_i64).unwrap_or(0);
        let character = parsed
            .get("character")
            .and_then(Json::as_i64)
            .unwrap_or(0);
        let new_name = parsed
            .get("newName")
            .and_then(Json::as_str)
            .map(|s| s.to_string());
        let mut guard = match self.lsp.lock() {
            Ok(g) => g,
            Err(_) => return Response::error(500, "LSP session lock poisoned"),
        };
        // Spawn lazily; respawn once if the server died, so a
        // crashed language server never wedges the editor.
        for attempt in 0..2 {
            let dead = match guard.as_mut() {
                None => true,
                Some(session) => !session.alive(),
            };
            if dead {
                match LspSession::start(&self.yevc) {
                    Ok(session) => *guard = Some(session),
                    Err(e) => {
                        return Response::error(
                            500,
                            &format!("cannot start yevc lsp: {e}"),
                        )
                    }
                }
            }
            let session = guard.as_mut().unwrap();
            match session.query(source, &action, line, character, new_name.as_deref()) {
                Ok((result, published)) => {
                    let mut diagnostics = normalize_lsp_diagnostics(&published, None);
                    if action == "diagnostics" {
                        let pulled =
                            normalize_lsp_diagnostics(&[], result.get("items"));
                        if !pulled.is_empty() || diagnostics.is_empty() {
                            diagnostics = pulled;
                        }
                    }
                    let body = Json::obj(vec![
                        ("ok", Json::Bool(true)),
                        ("phase", Json::str("lsp")),
                        ("action", Json::str(action.clone())),
                        ("server", session.server_info.clone()),
                        ("result", result),
                        ("diagnostics", Json::Arr(diagnostics)),
                        ("published", Json::Arr(published)),
                    ]);
                    return Response::json(200, json::stringify(&body) + "\n");
                }
                Err(e) => {
                    let alive = session.alive();
                    if attempt == 0 && !alive {
                        *guard = None;
                        continue;
                    }
                    // Semantic errors from the server (rename
                    // validation, unformattable document, ...)
                    // are the answer, not a transport failure.
                    let status = if alive { 422 } else { 500 };
                    return Response::error(status, &e);
                }
            }
        }
        Response::error(500, "yevc lsp session failed after respawn")
    }

    /// Visual-debugger backend: a persistent real DAP session
    /// (`yevc dap <file>`). Start launches the instrumented
    /// program and waits for the first breakpoint stop;
    /// continue/next/stepIn/stepOut/pause release the paused
    /// debuggee and wait for its next stop — the variables and
    /// stack shown are the live program's, never a replay.
    fn dap(&self, request: &Request) -> Response {
        let parsed = match parse_body(request) {
            Ok(p) => p,
            Err(response) => return response,
        };
        let action = parsed
            .get("action")
            .and_then(Json::as_str)
            .unwrap_or("poll")
            .to_string();
        let mut guard = match self.dap.lock() {
            Ok(g) => g,
            Err(_) => return Response::error(500, "DAP session lock poisoned"),
        };
        let mut evaluation = Json::Null;
        let outcome: Result<(), String> = (|| {
            match action.as_str() {
                "start" => {
                    let source = parsed
                        .get("source")
                        .and_then(Json::as_str)
                        .ok_or("dap start needs a \"source\" string")?;
                    if source.len() > MAX_SOURCE {
                        return Err("source is over the size limit".into());
                    }
                    if let Some(old) = guard.as_mut() {
                        old.disconnect();
                    }
                    *guard = None;
                    let lines: Vec<i64> = parsed
                        .get("breakpoints")
                        .and_then(Json::as_arr)
                        .map(|items| {
                            items
                                .iter()
                                .filter_map(|item| {
                                    item.as_i64().or_else(|| {
                                        item.as_str().and_then(|s| s.parse().ok())
                                    })
                                })
                                .filter(|line| *line >= 1)
                                .take(64)
                                .collect()
                        })
                        .unwrap_or_default();
                    let functions = string_list(parsed.get("functionBreakpoints"), 64);
                    let stop_on_entry = parsed
                        .get("stopOnEntry")
                        .and_then(Json::as_bool)
                        .unwrap_or(false);
                    let args = string_list(parsed.get("args"), 32);
                    let session = DapSession::start(
                        &self.yevc,
                        source,
                        &lines,
                        &functions,
                        stop_on_entry,
                        &args,
                    )?;
                    *guard = Some(session);
                    Ok(())
                }
                "continue" | "next" | "stepIn" | "stepOut" | "pause" => {
                    let session = guard
                        .as_mut()
                        .ok_or("no debug session; start one first")?;
                    session.control(&action)
                }
                "poll" => {
                    if let Some(session) = guard.as_mut() {
                        session.poll();
                    }
                    Ok(())
                }
                "setBreakpoints" => {
                    let lines: Vec<i64> = parsed
                        .get("breakpoints")
                        .and_then(Json::as_arr)
                        .map(|items| {
                            items
                                .iter()
                                .filter_map(|item| item.as_i64())
                                .filter(|line| *line >= 1)
                                .take(64)
                                .collect()
                        })
                        .unwrap_or_default();
                    let session = guard
                        .as_mut()
                        .ok_or("no debug session; start one first")?;
                    session.set_breakpoints(&lines)
                }
                "evaluate" => {
                    let expression = parsed
                        .get("expression")
                        .and_then(Json::as_str)
                        .ok_or("evaluate needs an \"expression\"")?;
                    let session = guard
                        .as_mut()
                        .ok_or("no debug session; start one first")?;
                    evaluation = session.evaluate(expression)?;
                    Ok(())
                }
                "setVariable" => {
                    let name = parsed
                        .get("name")
                        .and_then(Json::as_str)
                        .ok_or("setVariable needs a \"name\"")?;
                    let value = parsed
                        .get("value")
                        .and_then(Json::as_str)
                        .ok_or("setVariable needs a \"value\"")?;
                    let session = guard
                        .as_mut()
                        .ok_or("no debug session; start one first")?;
                    evaluation = session.set_variable(name, value)?;
                    Ok(())
                }
                "stop" => {
                    if let Some(session) = guard.as_mut() {
                        session.disconnect();
                    }
                    *guard = None;
                    Ok(())
                }
                other => Err(format!(
                    "dap action must be start|continue|next|stepIn|stepOut|pause|poll|setBreakpoints|evaluate|setVariable|stop (got {other})"
                )),
            }
        })();
        match outcome {
            Ok(()) => {
                let snapshot = match guard.as_mut() {
                    Some(session) => session.snapshot(),
                    None => Json::obj(vec![
                        ("state", Json::str("none")),
                        ("output", Json::str("")),
                        ("stack_frames", Json::Arr(vec![])),
                        ("variables", Json::Arr(vec![])),
                        ("breakpoints", Json::Arr(vec![])),
                    ]),
                };
                let body = Json::obj(vec![
                    ("ok", Json::Bool(true)),
                    ("phase", Json::str("dap")),
                    ("action", Json::str(action)),
                    ("session", snapshot),
                    ("evaluation", evaluation),
                ]);
                Response::json(200, json::stringify(&body) + "\n")
            }
            Err(e) => Response::error(422, &e),
        }
    }

    /// Local package registry panel. Search/detail cover the
    /// real local registry directory (through `yevc registry
    /// search` + disk scan) beside the std catalog, labelled by
    /// source; install/remove edit the manifest text; publish,
    /// yank/unyank and audit delegate to the compiler's own
    /// registry commands; tls-start/status/stop manage a local
    /// `yevc registry serve` TLS child on loopback. No public
    /// registry is claimed or contacted.
    fn registry(&self, request: &Request) -> Response {
        let parsed = match parse_body(request) {
            Ok(p) => p,
            Err(response) => return response,
        };
        let action = parsed
            .get("action")
            .and_then(Json::as_str)
            .unwrap_or("search")
            .to_string();
        let query = parsed.get("query").and_then(Json::as_str).unwrap_or("");
        let name = parsed.get("name").and_then(Json::as_str).unwrap_or("");
        let version = parsed.get("version").and_then(Json::as_str).unwrap_or("");
        let manifest = parsed.get("manifest").and_then(Json::as_str).unwrap_or("");
        let installed: Vec<String> = manifest
            .lines()
            .filter_map(|l| l.split('=').next())
            .map(|k| k.trim().to_string())
            .filter(|k| !k.is_empty() && !k.starts_with('['))
            .collect();
        let registry_dir = self.registry_dir.clone();
        let need_registry = |action: &str| -> Result<PathBuf, Response> {
            registry_dir.clone().ok_or_else(|| {
                Response::error(
                    409,
                    &format!(
                        "registry {action} needs a local registry directory; \
                         restart with --registry <dir> (not --no-registry)"
                    ),
                )
            })
        };
        match action.as_str() {
            "search" => {
                let (entries, note) = local_registry::search(
                    &self.yevc,
                    registry_dir.as_deref(),
                    &self.std_dir(),
                    query,
                );
                let packages: Vec<Json> = entries
                    .iter()
                    .take(120)
                    .map(|e| e.to_json(installed.contains(&e.name)))
                    .collect();
                let tls = self.tls_status_json();
                let body = Json::obj(vec![
                    ("ok", Json::Bool(true)),
                    ("phase", Json::str("registry")),
                    ("action", Json::str("search")),
                    ("source", Json::str(note)),
                    (
                        "registry_dir",
                        registry_dir
                            .as_ref()
                            .map(|d| Json::str(d.to_string_lossy().to_string()))
                            .unwrap_or(Json::Null),
                    ),
                    ("packages", Json::Arr(packages)),
                    ("tls", tls),
                ]);
                Response::json(200, json::stringify(&body) + "\n")
            }
            "detail" => {
                let (entries, note) = local_registry::search(
                    &self.yevc,
                    registry_dir.as_deref(),
                    &self.std_dir(),
                    name,
                );
                match entries.iter().find(|e| e.name == name) {
                    Some(entry) => {
                        let body = Json::obj(vec![
                            ("ok", Json::Bool(true)),
                            ("phase", Json::str("registry")),
                            ("action", Json::str("detail")),
                            ("source", Json::str(note)),
                            ("package", entry.to_json(installed.contains(&entry.name))),
                        ]);
                        Response::json(200, json::stringify(&body) + "\n")
                    }
                    None => Response::error(
                        404,
                        "package is not in the local registry or std catalog",
                    ),
                }
            }
            "install" | "remove" => {
                let (entries, _) = local_registry::search(
                    &self.yevc,
                    registry_dir.as_deref(),
                    &self.std_dir(),
                    name,
                );
                let Some(entry) = entries.iter().find(|e| e.name == name) else {
                    return Response::error(
                        404,
                        "package is not in the local registry or std catalog",
                    );
                };
                let mut lines: Vec<String> =
                    manifest.lines().map(|l| l.to_string()).collect();
                if action == "install" {
                    let chosen = if !version.is_empty() {
                        version.to_string()
                    } else {
                        entry.version.clone()
                    };
                    if entry.source == "local-registry"
                        && entry.yanked_versions.contains(&chosen)
                    {
                        return Response::error(
                            409,
                            &format!("{name} {chosen} is yanked in the local registry"),
                        );
                    }
                    let requirement = if entry.source == "std" {
                        "std".to_string()
                    } else {
                        format!("^{chosen}")
                    };
                    lines.retain(|l| {
                        l.split('=').next().map(|k| k.trim()) != Some(name)
                    });
                    if !lines.iter().any(|l| l.trim() == "[dependencies]") {
                        lines.push("[dependencies]".into());
                    }
                    lines.push(format!("{name} = \"{requirement}\""));
                } else {
                    lines.retain(|l| {
                        l.split('=').next().map(|k| k.trim()) != Some(name)
                    });
                }
                let next = lines.join("\n") + "\n";
                let body = Json::obj(vec![
                    ("ok", Json::Bool(true)),
                    ("phase", Json::str("registry")),
                    ("action", Json::str(action.clone())),
                    ("name", Json::str(name.to_string())),
                    ("source", Json::str(entry.source.clone())),
                    ("manifest", Json::str(next)),
                ]);
                Response::json(200, json::stringify(&body) + "\n")
            }
            "publish" => {
                let dir = match need_registry("publish") {
                    Ok(d) => d,
                    Err(response) => return response,
                };
                let source = parsed.get("source").and_then(Json::as_str).unwrap_or("");
                if source.is_empty() || source.len() > MAX_SOURCE {
                    return Response::error(
                        400,
                        "publish needs the package \"source\" (editor buffer)",
                    );
                }
                let description = parsed
                    .get("description")
                    .and_then(Json::as_str)
                    .unwrap_or("");
                let license = parsed.get("license").and_then(Json::as_str).unwrap_or("");
                match local_registry::publish_buffer(
                    &self.yevc,
                    &dir,
                    name,
                    version,
                    description,
                    license,
                    source,
                ) {
                    Ok(out) => {
                        let body = Json::obj(vec![
                            ("ok", Json::Bool(out.exit == Some(0))),
                            ("phase", Json::str("registry")),
                            ("action", Json::str("publish")),
                            ("name", Json::str(name.to_string())),
                            ("version", Json::str(version.to_string())),
                            (
                                "exit",
                                out.exit.map(|c| Json::num(c as i64)).unwrap_or(Json::Null),
                            ),
                            ("stdout", Json::str(out.stdout)),
                            ("stderr", Json::str(out.stderr)),
                        ]);
                        Response::json(
                            if out.exit == Some(0) { 200 } else { 422 },
                            json::stringify(&body) + "\n",
                        )
                    }
                    Err(e) => Response::error(400, &e),
                }
            }
            "yank" | "unyank" => {
                let dir = match need_registry(&action) {
                    Ok(d) => d,
                    Err(response) => return response,
                };
                if name.is_empty() || version.is_empty() {
                    return Response::error(400, "yank/unyank need name and version");
                }
                match local_registry::run_yevc(
                    &self.yevc,
                    &[&action, name, version, &dir.to_string_lossy()],
                    Duration::from_secs(15),
                ) {
                    Ok(out) => {
                        let body = Json::obj(vec![
                            ("ok", Json::Bool(out.exit == Some(0))),
                            ("phase", Json::str("registry")),
                            ("action", Json::str(action.clone())),
                            ("name", Json::str(name.to_string())),
                            ("version", Json::str(version.to_string())),
                            (
                                "exit",
                                out.exit.map(|c| Json::num(c as i64)).unwrap_or(Json::Null),
                            ),
                            ("stdout", Json::str(out.stdout)),
                            ("stderr", Json::str(out.stderr)),
                        ]);
                        Response::json(
                            if out.exit == Some(0) { 200 } else { 422 },
                            json::stringify(&body) + "\n",
                        )
                    }
                    Err(e) => Response::error(500, &e),
                }
            }
            "audit" => {
                let dir = match need_registry("audit") {
                    Ok(d) => d,
                    Err(response) => return response,
                };
                match local_registry::run_yevc(
                    &self.yevc,
                    &["registry", "audit", &dir.to_string_lossy()],
                    Duration::from_secs(15),
                ) {
                    Ok(out) => {
                        let body = Json::obj(vec![
                            ("ok", Json::Bool(out.exit == Some(0))),
                            ("phase", Json::str("registry")),
                            ("action", Json::str("audit")),
                            (
                                "exit",
                                out.exit.map(|c| Json::num(c as i64)).unwrap_or(Json::Null),
                            ),
                            ("stdout", Json::str(out.stdout)),
                            ("stderr", Json::str(out.stderr)),
                        ]);
                        Response::json(200, json::stringify(&body) + "\n")
                    }
                    Err(e) => Response::error(500, &e),
                }
            }
            "tls-start" => {
                let dir = match need_registry("tls-start") {
                    Ok(d) => d,
                    Err(response) => return response,
                };
                let port = parsed
                    .get("port")
                    .and_then(Json::as_i64)
                    .filter(|p| (0..=65535).contains(p))
                    .map(|p| p as u16);
                let cert = parsed
                    .get("cert")
                    .and_then(Json::as_str)
                    .filter(|s| !s.is_empty())
                    .map(PathBuf::from);
                let key = parsed
                    .get("key")
                    .and_then(Json::as_str)
                    .filter(|s| !s.is_empty())
                    .map(PathBuf::from);
                let mut guard = match self.tls_registry.lock() {
                    Ok(g) => g,
                    Err(_) => return Response::error(500, "TLS registry lock poisoned"),
                };
                if let Some(old) = guard.as_mut() {
                    if old.alive() {
                        let body = Json::obj(vec![
                            ("ok", Json::Bool(true)),
                            ("phase", Json::str("registry")),
                            ("action", Json::str("tls-start")),
                            ("tls", old.status_json()),
                        ]);
                        return Response::json(200, json::stringify(&body) + "\n");
                    }
                }
                *guard = None;
                match local_registry::start_tls(
                    &self.yevc,
                    &dir,
                    port,
                    cert.as_deref(),
                    key.as_deref(),
                ) {
                    Ok(mut tls) => {
                        let status = tls.status_json();
                        *guard = Some(tls);
                        let body = Json::obj(vec![
                            ("ok", Json::Bool(true)),
                            ("phase", Json::str("registry")),
                            ("action", Json::str("tls-start")),
                            ("tls", status),
                        ]);
                        Response::json(200, json::stringify(&body) + "\n")
                    }
                    Err(e) => Response::error(500, &e),
                }
            }
            "tls-status" => {
                let body = Json::obj(vec![
                    ("ok", Json::Bool(true)),
                    ("phase", Json::str("registry")),
                    ("action", Json::str("tls-status")),
                    ("tls", self.tls_status_json()),
                ]);
                Response::json(200, json::stringify(&body) + "\n")
            }
            "tls-stop" => {
                if let Ok(mut guard) = self.tls_registry.lock() {
                    if let Some(tls) = guard.as_mut() {
                        tls.stop();
                    }
                    *guard = None;
                }
                let body = Json::obj(vec![
                    ("ok", Json::Bool(true)),
                    ("phase", Json::str("registry")),
                    ("action", Json::str("tls-stop")),
                    ("tls", Json::obj(vec![("running", Json::Bool(false))])),
                ]);
                Response::json(200, json::stringify(&body) + "\n")
            }
            _ => Response::error(
                400,
                "registry action must be search|detail|install|remove|publish|yank|unyank|audit|tls-start|tls-status|tls-stop",
            ),
        }
    }

    fn tls_status_json(&self) -> Json {
        match self.tls_registry.lock() {
            Ok(mut guard) => match guard.as_mut() {
                Some(tls) => tls.status_json(),
                None => Json::obj(vec![("running", Json::Bool(false))]),
            },
            Err(_) => Json::obj(vec![("running", Json::Bool(false))]),
        }
    }

    /// Build an installable Android APK from the current source
    /// through the project's local APK script
    /// (studio/scripts/build-apk.sh). The APK bytes return as
    /// base64 so the browser can download the file; failure
    /// returns the script's own output, never a fake success.
    fn build_apk(&self, request: &Request) -> Response {
        let parsed = match parse_body(request) {
            Ok(p) => p,
            Err(response) => return response,
        };
        let app_name = parsed.get("name").and_then(Json::as_str).unwrap_or("yev-app")
            .chars().filter(|c| c.is_ascii_alphanumeric() || *c == '-' || *c == '_')
            .collect::<String>();
        let app_name = if app_name.is_empty() { "yev-app".to_string() } else { app_name };
        self.with_source(request, |studio, file, _stdin, _expected| {
            let root = studio.yevc.parent().and_then(|d| d.parent()).and_then(|d| d.parent())
                .map(|d| d.to_path_buf()).unwrap_or_else(|| PathBuf::from("."));
            let script = root.join("studio/scripts/build-apk.sh");
            if !script.is_file() {
                return Ok(format!(
                    "{{\"ok\":false,\"phase\":\"build-apk\",\"error\":{}}}\n",
                    json::quoted(&format!("APK build script not found at {}", script.display()))));
            }
            let out_dir = file.parent().ok_or("no temp dir")?.join("apk-out");
            std::fs::create_dir_all(&out_dir).map_err(|e| e.to_string())?;
            let mut cmd = Command::new("bash");
            cmd.arg(&script).arg(file).arg(&app_name)
                .arg("--slug").arg(&app_name)
                .arg("--out-dir").arg(&out_dir)
                .arg("--json")
                .env("YEVC", &studio.yevc);
            let result = run_process(cmd, None, Duration::from_secs(600))?;
            let apk = out_dir.join(format!("{app_name}.apk"));
            if result.exit != Some(0) || !apk.is_file() {
                return Ok(format!(
                    "{{\"ok\":false,\"phase\":\"build-apk\",\"exit\":{},\"stdout\":{},\"stderr\":{}}}\n",
                    result.exit.map(|c| c.to_string()).unwrap_or_else(|| "null".into()),
                    json::quoted(&clean_output(&result.stdout, file)),
                    json::quoted(&clean_output(&result.stderr, file))));
            }
            let bytes = std::fs::read(&apk).map_err(|e| e.to_string())?;
            Ok(format!(
                "{{\"ok\":true,\"phase\":\"build-apk\",\"name\":{},\"size\":{},\"apk_base64\":{},\"stdout\":{}}}\n",
                json::quoted(&format!("{app_name}.apk")), bytes.len(),
                json::quoted(&crate::base64::encode(&bytes)),
                json::quoted(&clean_output(&result.stdout, file))))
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

/// Normalize LSP diagnostics (publishDiagnostics notifications
/// and/or a pull-diagnostic `items` array) to the UI shape
/// `{file,line,column,severity,code,message}` with 1-based
/// line/column. Severity: LSP 1=error, 2=warning, 3/4=info/hint.
fn normalize_lsp_diagnostics(published: &[Json], items: Option<&Json>) -> Vec<Json> {
    let mut out: Vec<Json> = Vec::new();
    let mut push = |uri: &str, diag: &Json| {
        let start = diag
            .get("range")
            .and_then(|r| r.get("start"))
            .cloned()
            .unwrap_or(Json::Null);
        let line = start.get("line").and_then(Json::as_i64).unwrap_or(0) + 1;
        let column = start.get("character").and_then(Json::as_i64).unwrap_or(0) + 1;
        let severity = match diag.get("severity").and_then(Json::as_i64) {
            Some(2) => "warning",
            Some(3) | Some(4) => "info",
            _ => "error",
        };
        let code = match diag.get("code") {
            Some(Json::Str(c)) => c.clone(),
            Some(Json::Num(n)) => format!("{}", *n as i64),
            _ => String::new(),
        };
        let file = uri
            .rsplit('/')
            .next()
            .filter(|name| !name.is_empty())
            .unwrap_or("main.yev")
            .to_string();
        out.push(Json::obj(vec![
            ("file", Json::str(file)),
            ("uri", Json::str(uri.to_string())),
            ("line", Json::num(line)),
            ("column", Json::num(column)),
            ("severity", Json::str(severity)),
            ("code", Json::str(code)),
            (
                "message",
                Json::str(
                    diag.get("message")
                        .and_then(Json::as_str)
                        .unwrap_or("")
                        .to_string(),
                ),
            ),
            ("source", Json::str("yevc lsp")),
        ]));
    };
    for note in published {
        let params = note.get("params").cloned().unwrap_or(Json::Null);
        let uri = params
            .get("uri")
            .and_then(Json::as_str)
            .unwrap_or("main.yev")
            .to_string();
        if let Some(Json::Arr(diags)) = params.get("diagnostics") {
            for diag in diags {
                push(&uri, diag);
            }
        }
    }
    if let Some(Json::Arr(diags)) = items {
        for diag in diags {
            push("main.yev", diag);
        }
    }
    out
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
    /// Manifest key(s) when the dependency is renamed
    /// (`alias = { package = "real", ... }`); empty otherwise.
    alias: String,
    version: String,
    source: String,
    license: String,
    checksum: String,
    signer: String,
    /// Entry-hash pin from the lock dependency line
    /// (third field), empty when the lock has none.
    entry_hash: String,
    /// Closure22 integrity verdict against a supplied
    /// verify bundle: verified | verified-unsigned |
    /// sha256-only | mismatch | signature-invalid |
    /// no-pin | error | not-provided.
    integrity: String,
    /// Package digest computed from supplied bytes.
    digest: String,
    /// direct | dev | build | target | target-dev |
    /// target-build | transitive | member
    kind: String,
    direct: bool,
    locked: bool,
    /// Closure24: the manifest requirement text(s)
    /// behind this row (`latest`, `^1.0.0`, …), so a
    /// locked row shows what was asked for beside
    /// what was pinned, and a dist-tag beside a
    /// target requirement stays visible instead of
    /// collapsing into the locked version.
    requirement: String,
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

/// One user-supplied package bundle for integrity
/// verification (closure22). Bytes come from the request,
/// never from the network or disk: the viewer fetches
/// nothing, by design.
struct VerifyPackage {
    name: String,
    version: String,
    entry: String,
    /// The package's own yev.toml text, when supplied;
    /// its [package] name/version/entry must agree with
    /// the bundle/lock row or the verdict is an error.
    manifest: String,
    signature: String,
    files: Vec<(String, Vec<u8>)>,
}

const MAX_VERIFY_PACKAGES: usize = 64;
const MAX_VERIFY_FILES: usize = 512;
const MAX_VERIFY_BYTES: usize = 32 * 1024 * 1024;

fn parse_verify_bundles(parsed: &Json) -> Result<Vec<VerifyPackage>, String> {
    let Some(items) = parsed.get("verify") else {
        return Ok(Vec::new());
    };
    let Some(items) = items.as_arr() else {
        return Err("\"verify\" must be an array of package bundles".to_string());
    };
    if items.len() > MAX_VERIFY_PACKAGES {
        return Err(format!(
            "\"verify\" holds more than {MAX_VERIFY_PACKAGES} packages"
        ));
    }
    let mut out = Vec::new();
    let mut total_bytes = 0usize;
    for item in items {
        let field = |key: &str| {
            item.get(key)
                .and_then(Json::as_str)
                .unwrap_or("")
                .to_string()
        };
        let name = field("name");
        if name.is_empty() {
            return Err("each \"verify\" bundle needs a \"name\"".to_string());
        }
        let Some(file_items) = item.get("files").and_then(Json::as_arr) else {
            return Err(format!("verify bundle `{name}` needs a \"files\" array"));
        };
        if file_items.len() > MAX_VERIFY_FILES {
            return Err(format!(
                "verify bundle `{name}` holds more than {MAX_VERIFY_FILES} files"
            ));
        }
        let mut files = Vec::new();
        for f in file_items {
            let path = f.get("path").and_then(Json::as_str).unwrap_or("");
            if path.is_empty()
                || path.starts_with('/')
                || path.split('/').any(|p| p == ".." || p.is_empty())
            {
                return Err(format!(
                    "verify bundle `{name}` has an unsafe file path `{path}`"
                ));
            }
            if files.iter().any(|(p, _): &(String, Vec<u8>)| p == path) {
                return Err(format!("verify bundle `{name}` lists `{path}` twice"));
            }
            let bytes = if let Some(b64) = f.get("content_base64").and_then(Json::as_str) {
                crate::base64::decode(b64)
                    .map_err(|e| format!("verify bundle `{name}` file `{path}`: {e}"))?
            } else if let Some(text) = f.get("content").and_then(Json::as_str) {
                text.as_bytes().to_vec()
            } else {
                return Err(format!(
                    "verify bundle `{name}` file `{path}` needs \"content\" or \"content_base64\""
                ));
            };
            total_bytes += bytes.len();
            if total_bytes > MAX_VERIFY_BYTES {
                return Err("\"verify\" bundles are over the size limit".to_string());
            }
            files.push((path.to_string(), bytes));
        }
        out.push(VerifyPackage {
            name,
            version: field("version"),
            entry: field("entry"),
            manifest: field("manifest"),
            signature: field("signature"),
            files,
        });
    }
    Ok(out)
}

/// [package] name/version/entry from a package's own
/// manifest text (empty strings when absent).
fn package_manifest_fields(manifest: &str) -> (String, String, String) {
    let (mut name, mut version, mut entry) = (String::new(), String::new(), String::new());
    let mut in_package = false;
    for line in manifest.lines() {
        let line = line.trim();
        if line.starts_with('[') {
            in_package = line.split('#').next().unwrap_or(line).trim() == "[package]";
            continue;
        }
        if !in_package {
            continue;
        }
        if let Some((key, value)) = line.split_once('=') {
            match key.trim() {
                "name" => name = toml_string_value(value),
                "version" => version = toml_string_value(value),
                "entry" => entry = toml_string_value(value),
                _ => {}
            }
        }
    }
    (name, version, entry)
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
/// [dev-dependencies], [build-dependencies] and the
/// [target.*.*] forms, labelled distinctly); a renamed
/// dependency (`alias = { package = "real", ... }`) is
/// keyed by its real package name -- the name the lockfile
/// pins -- with the alias kept for display, so it annotates
/// its lock row instead of appearing again as unlocked.
/// Pins are applied after the whole lockfile is read (line
/// order is not part of the format) and a pin naming no
/// locked package, a conflicting duplicate pin, or a
/// malformed member/dependency line is a diagnostic, never
/// silently dropped. When a
/// lockfile is supplied the resolved lock rows are the
/// table (one row per name+version, so multi-version graphs
/// stay visible), annotated with the manifest kind, plus
/// any manifest requirement the lock does not cover
/// (`locked:false`). Nothing is fetched here, by design.
/// Closure22: `dev-dependency` lock lines (batch 21-b)
/// parse as dev rows with their own sha256/signer pins;
/// closure23: `build-dependency` / `optional-dependency`
/// lock lines (batch 22-b) parse the same way as
/// build/optional rows, pins included, and verify
/// bundles check against them like dev pins. A manifest
/// `optional = true` requirement is an optional row
/// (target form: target-optional), not a direct one.
/// and supplied verify bundles are checked against the
/// pins: the package digest is recomputed exactly as
/// `yevc` computes it (SHA-256 over the canonical
/// payload of name/version/entry/entry-hash/per-file
/// sha256+size+path) and compared with the
/// `dependency-sha256` pin and the entry-hash pin; a
/// supplied Ed25519 signature is verified against the
/// `dependency-signer` pin over the same payload. The
/// verdict lands on the row as `integrity`; a row with
/// no bundle is `not-provided`, never silently "ok".
#[cfg(test)]
fn packages_json(manifest: &str, lock: &str) -> String {
    packages_json_verify(manifest, lock, &[])
}

/// Closure24: quoted strings of a TOML array value
/// (`["env", "network"]`, possibly accumulated over
/// several lines by the caller).
fn toml_string_array(value: &str) -> Vec<String> {
    let mut out = Vec::new();
    let mut chars = value.chars().peekable();
    while let Some(c) = chars.next() {
        if c == '"' || c == '\'' {
            let mut item = String::new();
            for next in chars.by_ref() {
                if next == c {
                    break;
                }
                item.push(next);
            }
            out.push(item);
        }
    }
    out
}

fn packages_json_verify(manifest: &str, lock: &str, verify: &[VerifyPackage]) -> String {
    let mut manifest_rows: Vec<PackageRow> = Vec::new();
    let mut section_kind = "";
    // Closure24: the build-script trust surface
    // ([package] build / [build] script, permissions,
    // include / [scripts] build) and manifest
    // diagnostics, surfaced beside the package table
    // instead of invisible in the viewer.
    let mut section_header = String::new();
    let mut build_script = String::new();
    let mut build_permissions: Vec<String> = Vec::new();
    let mut build_includes: Vec<String> = Vec::new();
    let mut manifest_diagnostics: Vec<String> = Vec::new();
    let mut pending_array: Option<(String, String)> = None;
    for line in manifest.lines() {
        let line = line.trim();
        if line.starts_with('[') {
            // A trailing comment does not change the section.
            let header = line.split('#').next().unwrap_or(line).trim();
            section_header = header.to_string();
            section_kind = if header == "[dependencies]" {
                "direct"
            } else if header == "[dev-dependencies]" {
                "dev"
            } else if header == "[build-dependencies]" {
                "build"
            } else if header == "[workspace.dependencies]" {
                // Closure24: workspace-shared
                // requirements are rows too, not
                // invisible until a member inherits.
                "workspace"
            } else if header.starts_with("[target.") && header.ends_with(".dependencies]") {
                "target"
            } else if header.starts_with("[target.") && header.ends_with(".dev-dependencies]") {
                "target-dev"
            } else if header.starts_with("[target.") && header.ends_with(".build-dependencies]") {
                "target-build"
            } else {
                ""
            };
            continue;
        }
        if line.is_empty() || line.starts_with('#') {
            continue;
        }
        // Closure24: multi-line [build] arrays
        // (permissions/include) accumulate until ']'.
        if let Some((key, mut acc)) = pending_array.take() {
            acc.push(' ');
            acc.push_str(line);
            if line.contains(']') {
                let values = toml_string_array(&acc);
                if key == "permissions" {
                    build_permissions = values;
                } else {
                    build_includes = values;
                }
            } else {
                pending_array = Some((key, acc));
            }
            continue;
        }
        if section_kind.is_empty() {
            if let Some((name, value)) = line.split_once('=') {
                let key = name.trim();
                let is_script_key = (section_header == "[package]" && key == "build")
                    || (section_header == "[build]" && key == "script")
                    || (section_header == "[scripts]" && key == "build");
                if is_script_key {
                    let script = toml_string_value(value);
                    if !build_script.is_empty() && build_script != script {
                        manifest_diagnostics.push(format!(
                            "build script declared as both `{build_script}` and `{script}`"
                        ));
                    } else {
                        build_script = script;
                    }
                } else if section_header == "[build]" && (key == "permissions" || key == "include")
                {
                    if value.contains(']') {
                        let values = toml_string_array(value);
                        if key == "permissions" {
                            build_permissions = values;
                        } else {
                            build_includes = values;
                        }
                    } else {
                        pending_array = Some((key.to_string(), value.to_string()));
                    }
                }
            }
            continue;
        }
        if let Some((name, value)) = line.split_once('=') {
            let key = name.trim().trim_matches('"').to_string();
            if key.is_empty() {
                continue;
            }
            // Renamed dependency: the lockfile pins the real
            // package name, the manifest key is only an alias.
            let real = toml_field(value, "package").unwrap_or_default();
            let (name, alias) = if real.is_empty() || real == key {
                (key, String::new())
            } else {
                (real, key)
            };
            let version = toml_field(value, "version").unwrap_or_else(|| toml_string_value(value));
            // Closure23: `optional = true` is its own
            // kind, so an optional lock row annotates
            // as optional instead of direct/target.
            let optional = toml_field(value, "optional").is_some_and(|v| v == "true")
                || value.contains("optional = true")
                || value.contains("optional=true");
            // Closure24: optional dev/build (and
            // their target forms) keep both facts;
            // before, an optional dev-dependency
            // annotated its lock row as plain dev and
            // the optional pin kind vanished.
            let kind = if optional {
                match section_kind {
                    "direct" => "optional",
                    "target" => "target-optional",
                    "dev" => "optional-dev",
                    "build" => "optional-build",
                    "target-dev" => "target-optional-dev",
                    "target-build" => "target-optional-build",
                    other => other,
                }
            } else {
                section_kind
            };
            manifest_rows.push(PackageRow {
                name,
                alias,
                requirement: version.clone(),
                version,
                source: toml_field(value, "source")
                    .or_else(|| toml_field(value, "path"))
                    .unwrap_or_default(),
                license: toml_field(value, "license").unwrap_or_default(),
                kind: kind.to_string(),
                direct: kind == "direct",
                ..Default::default()
            });
        }
    }

    // Lockfile rows: real v2 lines plus [[package]] compat.
    let mut lock_rows: Vec<PackageRow> = Vec::new();
    // (is_sha256, pin key, pin value), applied after the
    // whole lockfile is read so pin lines may precede the
    // dependency lines they annotate.
    let mut pins: Vec<(bool, String, String, String)> = Vec::new();
    let mut diagnostics: Vec<String> = manifest_diagnostics;
    if !build_includes.is_empty() && build_script.is_empty() {
        diagnostics.push(
            "[build] include declares generated files but no build script generates them"
                .to_string(),
        );
    }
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
                let parts: Vec<&str> = value.split_whitespace().collect();
                if parts.len() == 2 {
                    if lock_rows
                        .iter()
                        .any(|r| r.kind == "member" && r.name == parts[0])
                    {
                        diagnostics.push(format!("duplicate member pin: {value}"));
                    } else {
                        lock_rows.push(PackageRow {
                            name: parts[0].to_string(),
                            version: parts[1].to_string(),
                            kind: "member".to_string(),
                            locked: true,
                            ..Default::default()
                        });
                    }
                } else {
                    diagnostics.push(format!("malformed member pin: {value}"));
                }
            }
            "dependency" | "dev-dependency" | "build-dependency" | "optional-dependency" => {
                let parts: Vec<&str> = value.split_whitespace().collect();
                if parts.len() == 2 || parts.len() == 3 {
                    if lock_rows
                        .iter()
                        .any(|r| r.kind != "member" && r.name == parts[0] && r.version == parts[1])
                    {
                        diagnostics.push(format!("duplicate dependency pin: {value}"));
                    } else {
                        lock_rows.push(PackageRow {
                            name: parts[0].to_string(),
                            version: parts[1].to_string(),
                            entry_hash: parts.get(2).unwrap_or(&"").to_string(),
                            // Closure22: dev-only pins (21-b)
                            // are dev rows, not invisible.
                            // Closure23: build/optional pins
                            // (22-b) likewise.
                            kind: match key {
                                "dev-dependency" => "dev",
                                "build-dependency" => "build",
                                "optional-dependency" => "optional",
                                _ => "transitive",
                            }
                            .to_string(),
                            locked: true,
                            ..Default::default()
                        });
                    }
                } else {
                    diagnostics.push(format!("malformed dependency pin: {value}"));
                }
            }
            "dependency-sha256"
            | "dependency-signer"
            | "dev-dependency-sha256"
            | "dev-dependency-signer"
            | "build-dependency-sha256"
            | "build-dependency-signer"
            | "optional-dependency-sha256"
            | "optional-dependency-signer" => {
                let parts: Vec<&str> = value.split_whitespace().collect();
                if parts.len() == 2 {
                    pins.push((
                        key.ends_with("-sha256"),
                        parts[0].to_string(),
                        parts[1].to_string(),
                        key.to_string(),
                    ));
                } else {
                    diagnostics.push(format!("malformed {key} pin: {value}"));
                }
            }
            // Closure24: an unknown dependency-shaped
            // lock key (a future pin kind) is a
            // diagnostic, never silently dropped like
            // build/optional pins once were.
            other if other.contains("dependency") => {
                diagnostics.push(format!("unsupported lock key `{other}`"));
            }
            _ => {}
        }
    }
    flush(&mut current, &mut lock_rows);
    for (is_sha256, pin_key, pin_value, pin_label) in &pins {
        // Pin key is `name`, or `name@version` when the name
        // resolves at several versions; a bare name pin
        // applies to the (single) row of that name.
        let (pin_name, pin_version) = match pin_key.rsplit_once('@') {
            Some((n, v)) if !v.is_empty() => (n, Some(v)),
            _ => (pin_key.as_str(), None),
        };
        let mut matched = false;
        for row in lock_rows
            .iter_mut()
            .filter(|r| r.name == pin_name && pin_version.is_none_or(|v| v == r.version))
        {
            matched = true;
            let slot = if *is_sha256 {
                &mut row.checksum
            } else {
                &mut row.signer
            };
            if !slot.is_empty() && *slot != *pin_value {
                diagnostics.push(format!("conflicting {pin_label} pin for {pin_key}"));
            } else {
                *slot = pin_value.clone();
            }
        }
        if !matched {
            diagnostics.push(format!(
                "{pin_label} pin for {pin_key} has no dependency pin"
            ));
        }
    }
    if !lock.trim().is_empty() && lock_rows.is_empty() {
        diagnostics.push("no packages parsed from lockfile text".to_string());
    }

    let mut rows: Vec<PackageRow> = Vec::new();
    if lock_rows.is_empty() {
        rows = manifest_rows;
    } else {
        // Strongest requirement kind wins when one package is
        // required several ways (direct + dev, two aliases).
        let kind_rank = |kind: &str| match kind {
            "direct" => 0,
            "build" => 1,
            "target" => 2,
            "dev" => 3,
            "target-build" => 4,
            "target-dev" => 5,
            "optional" => 6,
            "target-optional" => 7,
            "workspace" => 8,
            "optional-dev" | "optional-build" => 9,
            "target-optional-dev" | "target-optional-build" => 10,
            _ => 11,
        };
        for mut row in lock_rows {
            let reqs: Vec<&PackageRow> = manifest_rows
                .iter()
                .filter(|r| r.name == row.name)
                .collect();
            if let Some(req) = reqs.iter().min_by_key(|r| kind_rank(&r.kind)) {
                row.kind = req.kind.clone();
                row.direct = req.direct;
                if row.license.is_empty() {
                    row.license = req.license.clone();
                }
                if row.source.is_empty() {
                    row.source = req.source.clone();
                }
            }
            // Closure24: every distinct manifest
            // requirement behind this pin, kind-tagged
            // when several declarations apply.
            let mut req_texts: Vec<String> = Vec::new();
            for req in &reqs {
                let text = if reqs.len() > 1 {
                    format!("{} {}", req.kind, req.requirement)
                } else {
                    req.requirement.clone()
                };
                if !req.requirement.is_empty() && !req_texts.contains(&text) {
                    req_texts.push(text);
                }
            }
            row.requirement = req_texts.join("; ");
            let mut aliases: Vec<&str> = Vec::new();
            for req in &reqs {
                if !req.alias.is_empty() && !aliases.contains(&req.alias.as_str()) {
                    aliases.push(req.alias.as_str());
                }
            }
            row.alias = aliases.join(", ");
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
    // Closure22: integrity verdicts from supplied bundles.
    for row in rows.iter_mut() {
        row.integrity = "not-provided".to_string();
    }
    for bundle in verify {
        let (m_name, m_version, m_entry) = package_manifest_fields(&bundle.manifest);
        let version = if !bundle.version.is_empty() {
            bundle.version.clone()
        } else {
            m_version.clone()
        };
        let Some(row) = rows
            .iter_mut()
            .find(|r| r.name == bundle.name && (version.is_empty() || r.version == version))
        else {
            diagnostics.push(format!(
                "verify bundle for {} {} matches no package row",
                bundle.name,
                if version.is_empty() {
                    "(any version)"
                } else {
                    &version
                }
            ));
            continue;
        };
        if row.integrity != "not-provided" {
            diagnostics.push(format!(
                "duplicate verify bundle for {} {}",
                row.name, row.version
            ));
            continue;
        }
        let entry = if !bundle.entry.is_empty() {
            bundle.entry.clone()
        } else if !m_entry.is_empty() {
            m_entry.clone()
        } else {
            "src/main.yev".to_string()
        };
        let fail = |row: &mut PackageRow, diagnostics: &mut Vec<String>, why: String| {
            row.integrity = "error".to_string();
            diagnostics.push(format!("verify {} {}: {why}", row.name, row.version));
        };
        if !m_name.is_empty() && m_name != bundle.name {
            fail(
                row,
                &mut diagnostics,
                format!("supplied manifest names package `{m_name}`"),
            );
            continue;
        }
        if !m_version.is_empty() && !row.version.is_empty() && m_version != row.version {
            fail(
                row,
                &mut diagnostics,
                format!(
                    "supplied manifest version {m_version} != locked {}",
                    row.version
                ),
            );
            continue;
        }
        let Some((_, entry_bytes)) = bundle.files.iter().find(|(p, _)| *p == entry) else {
            fail(
                row,
                &mut diagnostics,
                format!("entry file `{entry}` is not in the supplied files"),
            );
            continue;
        };
        let entry_hash = crate::hash::fnv_hash(entry_bytes);
        let package_files: Vec<crate::sign::PackageFile> = bundle
            .files
            .iter()
            .map(|(path, bytes)| crate::sign::PackageFile {
                path: path.clone(),
                sha256: crate::hash::sha256_hex(bytes),
                size: bytes.len() as u64,
            })
            .collect();
        let payload = crate::sign::canonical_package_payload(
            &row.name,
            &row.version,
            &entry,
            &entry_hash,
            &package_files,
        );
        row.digest = crate::hash::sha256_hex(&payload);
        if row.checksum.is_empty() && row.entry_hash.is_empty() {
            row.integrity = "no-pin".to_string();
            diagnostics.push(format!(
                "verify {} {}: lockfile has no sha256/entry-hash pin to check against",
                row.name, row.version
            ));
            continue;
        }
        let sha_ok = row.checksum.is_empty()
            || crate::hash::token_eq(&row.digest, &row.checksum.to_ascii_lowercase());
        let entry_ok = row.entry_hash.is_empty() || entry_hash == row.entry_hash;
        if !sha_ok || !entry_ok {
            row.integrity = "mismatch".to_string();
            diagnostics.push(format!(
                "verify {} {}: supplied bytes do not match the lockfile pin \
                 (digest {}, pin {})",
                row.name,
                row.version,
                &row.digest[..12.min(row.digest.len())],
                &row.checksum[..12.min(row.checksum.len())]
            ));
            continue;
        }
        if row.signer.is_empty() {
            row.integrity = "verified-unsigned".to_string();
        } else if bundle.signature.is_empty() {
            row.integrity = "sha256-only".to_string();
            diagnostics.push(format!(
                "verify {} {}: sha256 pin matches but no signature was supplied \
                 for signer pin {}",
                row.name,
                row.version,
                crate::sign::key_fingerprint(&row.signer)
            ));
        } else {
            match crate::sign::verify_package_signature(
                &row.name,
                &row.version,
                &entry,
                &entry_hash,
                &package_files,
                &row.signer,
                &bundle.signature,
            ) {
                Ok(_) => row.integrity = "verified".to_string(),
                Err(e) => {
                    row.integrity = "signature-invalid".to_string();
                    diagnostics.push(format!("verify {} {}: {e}", row.name, row.version));
                }
            }
        }
    }
    rows.sort_by(|a, b| a.name.cmp(&b.name).then(a.version.cmp(&b.version)));
    let items: Vec<String> = rows
        .iter()
        .map(|r| {
            format!(
                "{{\"name\":{},\"alias\":{},\"version\":{},\"source\":{},\"license\":{},\"checksum\":{},\"signer\":{},\"signer_fingerprint\":{},\"entry_hash\":{},\"digest\":{},\"integrity\":{},\"kind\":{},\"direct\":{},\"locked\":{},\"requirement\":{}}}",
                json::quoted(&r.name),
                json::quoted(&r.alias),
                json::quoted(&r.version),
                json::quoted(&r.source),
                json::quoted(&r.license),
                json::quoted(&r.checksum),
                json::quoted(&r.signer),
                json::quoted(&if r.signer.is_empty() {
                    String::new()
                } else {
                    crate::sign::key_fingerprint(&r.signer)
                }),
                json::quoted(&r.entry_hash),
                json::quoted(&r.digest),
                json::quoted(&r.integrity),
                json::quoted(&r.kind),
                r.direct,
                r.locked,
                json::quoted(&r.requirement)
            )
        })
        .collect();
    let diags: Vec<String> = diagnostics.iter().map(|d| json::quoted(d)).collect();
    // Closure24: the build-script trust surface, or
    // null when the manifest declares none.
    let build_script_json =
        if build_script.is_empty() && build_permissions.is_empty() && build_includes.is_empty() {
            "null".to_string()
        } else {
            let quoted_list = |values: &[String]| {
                values
                    .iter()
                    .map(|v| json::quoted(v))
                    .collect::<Vec<_>>()
                    .join(",")
            };
            format!(
                "{{\"script\":{},\"permissions\":[{}],\"include\":[{}]}}",
                json::quoted(&build_script),
                quoted_list(&build_permissions),
                quoted_list(&build_includes)
            )
        };
    format!(
        "{{\"ok\":true,\"phase\":\"packages\",\"packages\":[{}],\"build_script\":{},\"diagnostics\":[{}]}}\n",
        items.join(","),
        build_script_json,
        diags.join(",")
    )
}

/// Visual preview model: the ui_add_* widget declarations
/// in the source with literal geometry/text, which the UI
/// renders as boxes. Non-literal arguments are reported as
/// dynamic (null) instead of being guessed.
/// App identity for ui_add_* previews: name from the first
/// `// name | ...` header comment (else first panel/screen),
/// accents from the same table+hash as studio_identity_for
/// in std/studio_ui.yev.
fn studio_ui_identity_theme(source: &str, screens: &[String]) -> String {
    let mut name = String::new();
    for line in source.lines().take(4) {
        let t = line.trim().trim_start_matches('/').trim();
        if let Some((head, _)) = t.split_once('|') {
            let head = head.trim();
            if !head.is_empty() && head.chars().count() <= 24 {
                name = head.to_string();
                break;
            }
        }
    }
    if name.is_empty() {
        if let Some(at) = source.find("ui_add_panel(") {
            if let Some(q1) = source[at..].find('"') {
                let rest = &source[at + q1 + 1..];
                if let Some(q2) = rest.find('"') {
                    name = rest[..q2]
                        .split(['—', '-', '📦'])
                        .next()
                        .unwrap_or("")
                        .trim()
                        .to_string();
                }
            }
        }
    }
    if name.is_empty() {
        name = screens.first().cloned().unwrap_or_default();
    }
    let (accent, accent2, icon_style) = if name.contains("نبض") {
        ("#8b5cf6", "#d946ef", 0)
    } else if name.contains("سوق") {
        ("#ff9600", "#ff463c", 1)
    } else if name.contains("طقس") {
        ("#ff5e3a", "#db2777", 5)
    } else if name.contains("صرف") {
        ("#7c3aed", "#d946ef", 6)
    } else if name.contains("مكتب") {
        ("#05a05a", "#eab308", 7)
    } else if name.contains("لياق") || name.contains("صحت") {
        ("#e11d48", "#f97316", 8)
    } else {
        let mut hash: i64 = 0;
        for b in name.bytes() {
            hash = hash.wrapping_mul(31).wrapping_add(b as i64);
        }
        match hash.unsigned_abs() % 6 {
            0 => ("#8b5cf6", "#ec4899", 2),
            1 => ("#22c55e", "#84cc16", 3),
            2 => ("#0ea5e9", "#6366f1", 4),
            3 => ("#f43f5e", "#f97316", 2),
            4 => ("#14b8a6", "#3b82f6", 0),
            _ => ("#eab308", "#f97316", 1),
        }
    };
    format!(
        "{{\"engine\":\"studio-ui\",\"name\":{},\"accent\":{},\"accent2\":{},\"icon_style\":{}}}",
        json::quoted(&name),
        json::quoted(accent),
        json::quoted(accent2),
        icon_style
    )
}

fn preview_json(source: &str) -> String {
    preview_json_computed(source, &[], "")
}

fn preview_json_computed(
    source: &str,
    computed: &[(String, String)],
    computed_error: &str,
) -> String {
    const KINDS: &[(&str, &str)] = &[
        ("ui_add_panel", "panel"),
        ("ui_add_label", "label"),
        ("ui_add_button", "button"),
        ("ui_add_checkbox", "checkbox"),
        ("ui_add_slider", "slider"),
        ("ui_add_progress", "progress"),
        ("ui_add_textfield", "textfield"),
        ("ui_add_image", "image"),
        ("ui_add_video", "video"),
    ];
    let mut widgets: Vec<String> = Vec::new();
    let mut screens: Vec<String> = Vec::new();
    let mut current_screen = String::new();
    // Bottom-nav buttons (y >= 560, the studio_ui nav rule)
    // belong to every screen: apps author them once in a
    // nav_bar() helper before the first ui_screen (Makhzouni)
    // or repeat them per screen. Emit each label once with
    // screen "*" so the preview tab bar is always present
    // instead of being filtered out with the "" screen.
    let mut seen_nav: Vec<String> = Vec::new();
    for (line_no, line) in source.lines().enumerate() {
        // Function definitions of ui_add_* themselves are
        // not widgets.
        if line.trim_start().starts_with("fn ui_") {
            continue;
        }
        // ui_screen(app, &"name") starts a new screen;
        // following widgets belong to it, so the live
        // preview can show one phone screen at a time.
        if let Some(at) = line.find("ui_screen(") {
            let rest = &line[at..];
            if let Some(q1) = rest.find('"') {
                if let Some(q2) = rest[q1 + 1..].find('"') {
                    current_screen = rest[q1 + 1..q1 + 1 + q2].to_string();
                    if !screens.contains(&current_screen) {
                        screens.push(current_screen.clone());
                    }
                }
            }
        }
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
            let mut text = args
                .iter()
                .find_map(|a| {
                    let q1 = a.find('"')?;
                    let q2 = a[q1 + 1..].find('"')?;
                    Some(a[q1 + 1..q1 + 1 + q2].to_string())
                })
                .unwrap_or_default();
            for (key, value) in computed {
                text = text.replace(&format!("{{{key}}}"), value);
            }
            // Optional trailing numeric value (checkbox
            // checked, slider/progress value).
            let value = args
                .iter()
                .skip(5)
                .filter_map(|a| a.parse::<i64>().ok())
                .last()
                .map(|n| n.to_string())
                .unwrap_or_else(|| "null".to_string());
            let y_val: i64 = args
                .get(2)
                .and_then(|a| a.parse::<i64>().ok())
                .unwrap_or(0);
            let is_nav = *kind == "button" && y_val >= 560;
            if is_nav {
                if seen_nav.contains(&text) {
                    continue;
                }
                seen_nav.push(text.clone());
            }
            widgets.push(format!(
                "{{\"kind\":{},\"x\":{},\"y\":{},\"w\":{},\"h\":{},\"text\":{},\"line\":{},\"screen\":{},\"value\":{}}}",
                json::quoted(kind),
                num(1),
                num(2),
                num(3),
                num(4),
                json::quoted(&text),
                line_no + 1,
                json::quoted(if is_nav { "*" } else { &current_screen }),
                value
            ));
        }
    }
    // Real media players declared with media_image/media_video
    // (std/media_player.yev) render in the live preview too:
    // the source literal is the widget text, geometry comes
    // from the matching media_set_rect call when present.
    let mut media_rects: HashMap<String, (i64, i64, i64, i64)> = HashMap::new();
    for line in source.lines() {
        if let Some(at) = line.find("media_set_rect(") {
            let rest = &line[at + "media_set_rect(".len()..];
            let nums: Vec<i64> = rest
                .split(|c: char| !(c.is_ascii_digit() || c == '-'))
                .filter(|t| !t.is_empty() && *t != "-")
                .filter_map(|t| t.parse::<i64>().ok())
                .collect();
            let name = rest
                .split(',')
                .next()
                .unwrap_or("")
                .trim()
                .trim_start_matches("&mut ")
                .trim_start_matches('&')
                .rsplit('.')
                .next()
                .unwrap_or("")
                .trim()
                .to_string();
            if nums.len() >= 4 && !name.is_empty() {
                media_rects.insert(name, (nums[0], nums[1], nums[2], nums[3]));
            }
        }
    }
    let mut media_screen = String::new();
    for (line_no, line) in source.lines().enumerate() {
        if line.trim_start().starts_with("fn media_") {
            continue;
        }
        if let Some(at) = line.find("ui_screen(") {
            let rest = &line[at..];
            if let Some(q1) = rest.find('"') {
                if let Some(q2) = rest[q1 + 1..].find('"') {
                    media_screen = rest[q1 + 1..q1 + 1 + q2].to_string();
                }
            }
        }
        for (func, kind) in [("media_image(", "image"), ("media_video(", "video")] {
            let Some(at) = line.find(func) else { continue };
            let rest = &line[at + func.len()..];
            let Some(q1) = rest.find('"') else { continue };
            let Some(q2) = rest[q1 + 1..].find('"') else { continue };
            let src = &rest[q1 + 1..q1 + 1 + q2];
            let name = line[..at]
                .rsplit('=')
                .nth(1)
                .unwrap_or("")
                .split_whitespace()
                .last()
                .unwrap_or("")
                .rsplit('.')
                .next()
                .unwrap_or("")
                .trim_end_matches(':')
                .to_string();
            let (x, y, w, h) = media_rects
                .get(&name)
                .copied()
                .unwrap_or((16, 100, 328, 205));
            widgets.push(format!(
                "{{\"kind\":{},\"x\":{},\"y\":{},\"w\":{},\"h\":{},\"text\":{},\"line\":{},\"screen\":{},\"value\":null}}",
                json::quoted(kind), x, y, w, h,
                json::quoted(src), line_no + 1,
                json::quoted(&media_screen)
            ));
        }
    }
    // mui_* apps (adati/hisabati): closure72-c measure/arrange
    // layout preview (studio/src/mui_preview.rs) — the literal
    // mui tree with container nesting, flex/row/column/grid/
    // scroll arrangement, engine theme/RTL and design-parity
    // contract documented there. Replaces the closure71-c
    // static source-order stacking.
    let mut mui_theme = String::from("null");
    if !widgets.is_empty() {
        // ui_add_* identity, mirroring studio_identity_for in
        // std/studio_ui.yev (the phone renderer): the preview
        // must carry the app's own accent colours, not a fixed
        // studio purple, so Makhzouni previews rose/orange
        // exactly as its APK draws.
        mui_theme = studio_ui_identity_theme(source, &screens);
    }
    if widgets.is_empty() && source.contains("mui_") {
        let (mui_widgets, theme) =
            crate::mui_preview::mui_preview(source, computed);
        widgets.extend(mui_widgets);
        mui_theme = theme;
    }
    let screens_json: Vec<String> =
        screens.iter().map(|name| json::quoted(name)).collect();
    let computed_json: Vec<String> = computed
        .iter()
        .map(|(k, v)| format!("{}:{}", json::quoted(k), json::quoted(v)))
        .collect();
    format!(
        "{{\"ok\":true,\"phase\":\"preview\",\"widgets\":[{}],\"screens\":[{}],\"computed\":{{{}}},\"computed_error\":{},\"theme\":{},\"diagnostics\":[]}}\n",
        widgets.join(","),
        screens_json.join(","),
        computed_json.join(","),
        json::quoted(computed_error),
        mui_theme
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

/// Bundled professional demo app («نبض»), written in YEV,
/// opened from the Studio toolbar for live-preview trial.
pub const DEMO_APP_SOURCE: &str =
    include_str!("../demo-app/main.yev");

/// Second bundled professional demo app («سوقنا», a store /
/// sales app), written in YEV, opened from the Studio
/// toolbar for live-preview trial.
pub const DEMO_APP2_SOURCE: &str =
    include_str!("../demo-app2/main.yev");

/// Real-media trial: a real photo and a real video from
/// the project files, shown inside the live phone preview.
pub const DEMO_MEDIA_SOURCE: &str =
    include_str!("../demo-media/main.yev");

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    #[test]
    fn preview_computed_values_substitute_placeholders() {
        let source = "fn build_ui(app: &mut UiApp) -> Int {\n    ui_screen(app, &\"الرئيسية\");\n    ui_add_label(app, 16, 64, 296, 24, &\"أنجزت {done} من {total}\");\n    return 1;\n}\n";
        let computed = vec![
            ("done".to_string(), "2".to_string()),
            ("total".to_string(), "3".to_string()),
        ];
        let json = preview_json_computed(source, &computed, "");
        assert!(json.contains("أنجزت 2 من 3"), "{json}");
        assert!(json.contains("\"computed\":{\"done\":\"2\",\"total\":\"3\"}"), "{json}");
    }

    #[test]
    fn preview_mui_extracts_all_kinds_theme_and_colors() {
        // Closure71-c: mui_input/mui_switch/mui_app_bar were
        // invisible to the preview; theme + literal colours
        // never reached it; duplicate labels were dropped.
        let source = "fn main() -> Int {\n\
            var app = mui_app_new(360, 640);\n\
            mui_set_rtl(&mut app, true);\n\
            mui_set_dark_mode(&mut app, true);\n\
            let root = mui_root(&mut app);\n\
            mui_app_bar(&mut app, root, &\"مخزوني\");\n\
            mui_input(&mut app, root, &\"اسم المنتج\", &\"\");\n\
            mui_switch(&mut app, root, &\"تنبيهات المخزون\", true);\n\
            mui_slider(&mut app, root, &\"حد التنبيه\", 0, 100, 20);\n\
            var save = mui_button(&mut app, root, &\"حفظ\");\n\
            mui_set_background(&mut app, save, gfx_rgb(13, 148, 136));\n\
            mui_button(&mut app, root, &\"حفظ\");\n\
            mui_tab(&mut app, root, &\"الرئيسية\", true);\n\
            mui_tab(&mut app, root, &\"المنتجات\", false);\n\
            return 0;\n}\n";
        let json = preview_json(source);
        for needle in ["\"kind\":\"appbar\"", "\"kind\":\"textfield\"",
                       "\"kind\":\"switch\"", "\"kind\":\"slider\"",
                       "\"bg\":\"#0d9488\"",
                       "\"engine\":\"mui\"", "\"dark\":true",
                       "\"rtl\":true", "\"background\":\"#020617\"",
                       "\"primary\":\"#60a5fa\""] {
            assert!(json.contains(needle), "missing {needle}: {json}");
        }
        // Both identical save buttons survive.
        assert_eq!(json.matches("حفظ").count(), 2, "{json}");
        // Tabs pin to the bottom row, RTL-mirrored.
        assert!(json.contains("\"y\":576"), "{json}");
        assert!(json.contains("\"x\":180"), "{json}");
    }

    #[test]
    fn preview_mui_light_theme_and_studio_ui_identity_for_ui_add() {
        let mui = preview_json(
            "mui_text(&mut app, root, &\"مرحبًا\");\n");
        assert!(mui.contains("\"dark\":false"), "{mui}");
        assert!(mui.contains("\"background\":\"#f8fafc\""),
                "{mui}");
        let ui = preview_json(
            "ui_add_label(app, 16, 16, 328, 30, &\"مرحبًا\");\n");
        assert!(ui.contains("\"engine\":\"studio-ui\""), "{ui}");
    }

    #[test]
    fn preview_ui_add_nav_on_every_screen_and_app_identity() {
        // Makhzouni shape: nav authored once before the first
        // screen must reach every screen (screen "*"), once
        // per label, and the identity theme carries the app's
        // own rose/orange accents (studio_identity_for hash).
        let source = "// مخزوني | Makhzouni\nfn nav_bar(app: &mut UiApp) -> Int {\n    ui_add_button(app, 16, 578, 76, 46, &\"الرئيسية\");\n    ui_add_button(app, 100, 578, 76, 46, &\"المنتجات\");\n    return 1;\n}\nfn home(app: &mut UiApp) -> Int {\n    ui_screen(app, &\"الرئيسية\");\n    ui_add_button(app, 16, 578, 76, 46, &\"الرئيسية\");\n    ui_add_label(app, 16, 16, 328, 30, &\"أهلًا بك في مخزوني\");\n    return 1;\n}\n";
        let json = preview_json(source);
        assert_eq!(json.matches("\"screen\":\"*\"").count(), 2, "{json}");
        assert!(json.contains("\"name\":\"مخزوني\""), "{json}");
        assert!(json.contains("\"accent\":\"#f43f5e\""), "{json}");
        assert!(json.contains("\"accent2\":\"#f97316\""), "{json}");
    }

    #[test]
    fn preview_mui_layout_row_flex_rtl_and_tab_bar_flow() {
        // Closure72-c: row children share width by flex and
        // mirror in RTL (input flex 3 at the right, button
        // flex 1 at the left); a real mui_tab_bar flows in
        // column order at the 64dp token height instead of
        // being pinned to the bottom.
        let source = "fn build() -> Int {\n\
            var app = mui_app_new(360, 640);\n\
            mui_set_rtl(&mut app, true);\n\
            let root = mui_root(&mut app);\n\
            mui_app_bar(&mut app, root, &\"عاداتي\");\n\
            let input_row = mui_row(&mut app, root);\n\
            mui_set_margin(&mut app, input_row, 16, 0, 16, 0);\n\
            mui_set_gap(&mut app, input_row, 8);\n\
            let name_id = mui_input(&mut app, input_row, &\"عادة جديدة\", &\"\");\n\
            mui_set_flex(&mut app, name_id, 3);\n\
            let add_id = mui_button(&mut app, input_row, &\"إضافة\");\n\
            mui_set_flex(&mut app, add_id, 1);\n\
            let bar = mui_tab_bar(&mut app, root);\n\
            mui_tab(&mut app, bar, &\"الكل\", MUI_ICON_HOME);\n\
            mui_tab(&mut app, bar, &\"اليوم\", MUI_ICON_CLOCK);\n\
            mui_select_tab(&mut app, bar, 0);\n\
            return 0;\n}\n";
        let json = preview_json(source);
        // Appbar full-bleed 56, row at y=64 (gap 8), input
        // 240 wide at x=104 (59 high at 1.6x Arabic leading),
        // button 80 wide at x=16, centred in the row.
        for needle in [
            "\"kind\":\"appbar\",\"x\":0,\"y\":0,\"w\":360,\"h\":56",
            "\"kind\":\"textfield\",\"x\":104,\"y\":64,\"w\":240",
            "\"label\":\"عادة جديدة\"",
            "\"kind\":\"button\",\"x\":16,\"y\":69,\"w\":80,\"h\":48",
            "\"layout\":\"measure-arrange\"",
        ] {
            assert!(json.contains(needle), "missing {needle}: {json}");
        }
        // Tab bar below the row (64+59+8=131), tabs equal
        // 180 wide, RTL first tab at the right, selected.
        assert!(json.contains("\"kind\":\"tabbar\",\"x\":0,\"y\":131,\"w\":360,\"h\":64"), "{json}");
        assert!(json.contains("\"kind\":\"tab\",\"x\":180,\"y\":131,\"w\":180,\"h\":64"), "{json}");
        assert!(json.contains("\"text\":\"الكل\""), "{json}");
    }

    #[test]
    fn preview_mui_layout_grid_scroll_card_and_branches() {
        // Grid remainder columns + RTL mirror, card padding,
        // scroll clipping/content height, and default-state
        // branches (keyboard closed -> else branch only).
        let source = "fn build() -> Int {\n\
            var app = mui_app_new(360, 640);\n\
            mui_set_rtl(&mut app, true);\n\
            let root = mui_root(&mut app);\n\
            let grid = mui_grid(&mut app, root, 2);\n\
            mui_set_margin(&mut app, grid, 16, 0, 16, 0);\n\
            mui_button(&mut app, grid, &\"أ\");\n\
            mui_button(&mut app, grid, &\"ب\");\n\
            mui_button(&mut app, grid, &\"ج\");\n\
            let card = mui_card(&mut app, root);\n\
            mui_set_margin(&mut app, card, 16, 0, 16, 0);\n\
            mui_text(&mut app, card, &\"داخل البطاقة\");\n\
            mui_divider(&mut app, card);\n\
            let scroll = mui_scroll(&mut app, root);\n\
            mui_set_flex(&mut app, scroll, 1);\n\
            mui_button(&mut app, scroll, &\"صف واحد\");\n\
            let empty = mui_empty_state(&mut app, scroll, &\"فارغ\", &\"لا شيء هنا\");\n\
            mui_set_pref_size(&mut app, empty, 0, 500);\n\
            if app.keyboard_open {\n\
                mui_button(&mut app, root, &\"مفاتيح\");\n\
            } else {\n\
                mui_button(&mut app, root, &\"لوحة المفاتيح\");\n\
            }\n\
            return 0;\n}\n";
        let json = preview_json(source);
        // Grid cells (328-8)/2=160, RTL first at x=184.
        assert!(json.contains("\"x\":184,\"y\":0,\"w\":160,\"h\":48"), "{json}");
        assert!(json.contains("\"x\":16,\"y\":0,\"w\":160,\"h\":48"), "{json}");
        // Card child inset by 16 padding.
        assert!(json.contains("\"text\":\"داخل البطاقة\""), "{json}");
        assert!(json.contains("\"kind\":\"divider\""), "{json}");
        // Scroll content taller than viewport: clipped
        // empty state + scroll_max in theme.
        assert!(json.contains("\"kind\":\"scroll\""), "{json}");
        assert!(json.contains("\"clipped\":true"), "{json}");
        assert!(json.contains("\"scroll_content_h\":548"), "{json}");
        // Default branch: keyboard button, not the keys.
        assert!(json.contains("لوحة المفاتيح"), "{json}");
        assert!(!json.contains("\"text\":\"مفاتيح\""), "{json}");
    }

    #[test]
    fn preview_mui_layout_loop_template_and_dynamic_text() {
        // Literal loop bounds replicate the template; dynamic
        // text keeps its box instead of collapsing layout.
        let source = "fn build() -> Int {\n\
            var app = mui_app_new(360, 640);\n\
            mui_set_rtl(&mut app, true);\n\
            let root = mui_root(&mut app);\n\
            let chip_row = mui_row(&mut app, root);\n\
            mui_set_margin(&mut app, chip_row, 16, 0, 16, 0);\n\
            mui_set_gap(&mut app, chip_row, 4);\n\
            var col = 0;\n\
            while col < 4 {\n\
                let chip = mui_button(&mut app, chip_row, &chip_text);\n\
                mui_set_pref_size(&mut app, chip, 0, 40);\n\
                mui_set_flex(&mut app, chip, 1);\n\
                col = col + 1;\n\
            }\n\
            mui_text(&mut app, root, &summary);\n\
            mui_button(&mut app, root, &\"بعد الملخص\");\n\
            return 0;\n}\n";
        let json = preview_json(source);
        // Four chips of (328-12)/4=79.
        assert_eq!(json.matches("\"w\":79,\"h\":40").count(), 4, "{json}");
        // Dynamic label box (22 high) pushes the button down.
        assert!(json.contains("\"dynamic\":true"), "{json}");
        assert!(json.contains("\"text\":\"بعد الملخص\""), "{json}");
    }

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
    fn packages_renamed_build_target_and_pin_order() {
        // Closure21-d: a renamed dependency annotates its
        // real lock row (alias kept, no phantom unlocked
        // row), build/target kinds are labelled distinctly,
        // pins apply regardless of line order, and orphan /
        // conflicting / duplicate pins are diagnostics.
        let manifest = "[dependencies]\n\
                        alias = { package = \"real\", version = \"^1.0.0\" }\n\
                        real = \"^1.0.0\"\n\n\
                        [build-dependencies]\ncodegen = \"^0.2.0\"\n\n\
                        [target.'cfg(unix)'.dev-dependencies] # unix only\n\
                        unixonly = \"^3.0.0\"\n";
        let lock = "lock-version = \"2\"\n\
                    dependency-sha256 = \"real aaaa1111\"\n\
                    dependency = \"real 1.4.0 h1\"\n\
                    dependency = \"real 1.4.0 h1\"\n\
                    dependency-sha256 = \"real bbbb2222\"\n\
                    dependency-sha256 = \"ghost cccc3333\"\n\
                    dependency = \"codegen 0.2.1 h2\"\n\
                    member = \"broken\"\n";
        let json = packages_json(manifest, lock);
        assert_eq!(json.matches("\"name\":").count(), 3, "{json}");
        assert!(json.contains("\"alias\":\"alias\""), "{json}");
        assert!(json.contains("\"checksum\":\"aaaa1111\""), "{json}");
        assert!(json.contains("\"kind\":\"direct\""), "{json}");
        assert!(json.contains("\"kind\":\"build\""), "{json}");
        assert!(json.contains("\"kind\":\"target-dev\""), "{json}");
        assert!(json.contains("\"locked\":false"), "{json}");
        assert!(json.contains("duplicate dependency pin"), "{json}");
        assert!(json.contains("conflicting dependency-sha256 pin"), "{json}");
        assert!(
            json.contains("pin for ghost has no dependency pin"),
            "{json}"
        );
        assert!(json.contains("malformed member pin"), "{json}");
    }

    #[test]
    fn packages_verify_bundles_and_dev_pins() {
        // Closure22: dev-dependency lock lines parse as dev
        // rows, and supplied bundles verify against the
        // sha256/signer pins (digest recomputed as yevc
        // computes it); tampering and missing bundles are
        // named verdicts, never silent ok.
        let entry = b"fn core_value() -> Int { return 1; }\n".to_vec();
        let files = vec![crate::sign::PackageFile {
            path: "src/main.yev".to_string(),
            sha256: crate::hash::sha256_hex(&entry),
            size: entry.len() as u64,
        }];
        let entry_hash = crate::hash::fnv_hash(&entry);
        let payload = crate::sign::canonical_package_payload(
            "core",
            "1.2.0",
            "src/main.yev",
            &entry_hash,
            &files,
        );
        let digest = crate::hash::sha256_hex(&payload);
        let seed: [u8; 32] = crate::sign::hex_decode(
            "9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60",
        )
        .unwrap()
        .try_into()
        .unwrap();
        let (signer, signature) =
            crate::sign::sign_package(&seed, "core", "1.2.0", "src/main.yev", &entry_hash, &files);
        let lock = format!(
            "lock-version = \"2\"\n\
             dependency = \"core 1.2.0 {entry_hash}\"\n\
             dependency-sha256 = \"core {digest}\"\n\
             dependency-signer = \"core {signer}\"\n\
             dev-dependency = \"helper 0.3.0 h9\"\n\
             dev-dependency-sha256 = \"helper feedface\"\n\
             build-dependency = \"codegen 0.2.1 hb\"\n\
             build-dependency-sha256 = \"codegen cafebabe\"\n\
             build-dependency-signer = \"codegen buildsigner\"\n\
             optional-dependency = \"optlib 1.0.0 ho\"\n\
             optional-dependency-sha256 = \"optlib 0123abcd\"\n\
             optional-dependency-signer = \"optlib optsigner\"\n"
        );
        let bundle = VerifyPackage {
            name: "core".to_string(),
            version: "1.2.0".to_string(),
            entry: String::new(),
            manifest: "[package]\nname = \"core\"\nversion = \"1.2.0\"\n".to_string(),
            signature: signature.clone(),
            files: vec![("src/main.yev".to_string(), entry.clone())],
        };
        let json = packages_json_verify("", &lock, &[bundle]);
        assert!(json.contains("\"integrity\":\"verified\""), "{json}");
        assert!(json.contains("\"kind\":\"dev\""), "{json}");
        assert!(json.contains("\"checksum\":\"feedface\""), "{json}");
        // Closure23: build/optional pins parse as
        // build/optional rows with checksum+signer.
        assert!(json.contains("\"kind\":\"build\""), "{json}");
        assert!(json.contains("\"checksum\":\"cafebabe\""), "{json}");
        assert!(json.contains("\"signer\":\"buildsigner\""), "{json}");
        assert!(json.contains("\"kind\":\"optional\""), "{json}");
        assert!(json.contains("\"checksum\":\"0123abcd\""), "{json}");
        assert!(json.contains("\"signer\":\"optsigner\""), "{json}");
        // Manifest optional=true annotates optional,
        // not direct; orphan build pin is a diagnostic.
        let manifest = "[dependencies]\n\
                        optlib = { version = \"^1.0.0\", optional = true }\n";
        let json = packages_json(manifest, &lock);
        assert_eq!(json.matches("\"kind\":\"optional\"").count(), 1, "{json}");
        assert!(!json.contains("\"kind\":\"direct\""), "{json}");
        let orphan = packages_json(
            "",
            "lock-version = \"2\"\n\
             build-dependency-sha256 = \"ghost aaaa\"\n\
             optional-dependency = \"broken\"\n",
        );
        assert!(
            orphan.contains("build-dependency-sha256 pin for ghost has no dependency pin"),
            "{orphan}"
        );
        assert!(
            orphan.contains("malformed dependency pin: broken"),
            "{orphan}"
        );
        // Verify bundles check build/optional pins
        // exactly like dev pins.
        let tool_entry = b"fn tool() -> Int { return 2; }\n".to_vec();
        let tool_files = vec![crate::sign::PackageFile {
            path: "src/main.yev".to_string(),
            sha256: crate::hash::sha256_hex(&tool_entry),
            size: tool_entry.len() as u64,
        }];
        let tool_hash = crate::hash::fnv_hash(&tool_entry);
        let tool_digest = crate::hash::sha256_hex(&crate::sign::canonical_package_payload(
            "codegen",
            "0.2.1",
            "src/main.yev",
            &tool_hash,
            &tool_files,
        ));
        let tool_lock = format!(
            "lock-version = \"2\"\n\
             build-dependency = \"codegen 0.2.1 {tool_hash}\"\n\
             build-dependency-sha256 = \"codegen {tool_digest}\"\n\
             optional-dependency = \"optlib 1.0.0 {tool_hash}\"\n\
             optional-dependency-sha256 = \"optlib {tool_digest}\"\n"
        );
        let tool_bundle = VerifyPackage {
            name: "codegen".to_string(),
            version: "0.2.1".to_string(),
            entry: String::new(),
            manifest: String::new(),
            signature: String::new(),
            files: vec![("src/main.yev".to_string(), tool_entry.clone())],
        };
        let json = packages_json_verify("", &tool_lock, &[tool_bundle]);
        assert!(
            json.contains("\"integrity\":\"verified-unsigned\""),
            "{json}"
        );
        assert!(json.contains("\"kind\":\"optional\""), "{json}");
        assert!(json.contains("\"integrity\":\"not-provided\""), "{json}");
        // Tampered bytes mismatch; no signature is sha256-only.
        let tampered = VerifyPackage {
            name: "core".to_string(),
            version: String::new(),
            entry: String::new(),
            manifest: String::new(),
            signature,
            files: vec![("src/main.yev".to_string(), b"evil\n".to_vec())],
        };
        let json = packages_json_verify("", &lock, &[tampered]);
        assert!(json.contains("\"integrity\":\"mismatch\""), "{json}");
        let unsigned = VerifyPackage {
            name: "core".to_string(),
            version: String::new(),
            entry: String::new(),
            manifest: String::new(),
            signature: String::new(),
            files: vec![("src/main.yev".to_string(), entry)],
        };
        let json = packages_json_verify("", &lock, &[unsigned]);
        assert!(json.contains("\"integrity\":\"sha256-only\""), "{json}");
    }

    #[test]
    fn closure24_viewer_build_script_workspace_and_requirements() {
        let manifest = "[package]\nname = \"app\"\nversion = \"0.1.0\"\n\
                        entry = \"src/main.yev\"\nbuild = \"build.yev\"\n\n\
                        [build]\npermissions = [\"env\",\n  \"network\"]\n\
                        include = [\"generated.yev\"]\n\n\
                        [dependencies]\ncore = \"latest\"\n\n\
                        [target.linux.dependencies]\ncore = \"^1.0.0\"\n\n\
                        [workspace.dependencies]\nshared = \"^2.0.0\"\n\n\
                        [dev-dependencies]\nhelper = { version = \"^0.3.0\", optional = true }\n";
        let lock = "lock-version = \"2\"\n\
                    dependency = \"core 1.4.0 h1\"\n\
                    optional-dependency = \"helper 0.3.0 h2\"\n\
                    target-dependency = \"ghost 9.9.9 h3\"\n";
        let json = packages_json(manifest, lock);
        assert!(
            json.contains("\"build_script\":{\"script\":\"build.yev\""),
            "{json}"
        );
        assert!(
            json.contains("\"permissions\":[\"env\",\"network\"]"),
            "{json}"
        );
        assert!(json.contains("\"include\":[\"generated.yev\"]"), "{json}");
        assert!(json.contains("\"kind\":\"workspace\""), "{json}");
        assert!(json.contains("direct latest; target ^1.0.0"), "{json}");
        assert!(json.contains("\"kind\":\"optional-dev\""), "{json}");
        assert!(
            json.contains("unsupported lock key `target-dependency`"),
            "{json}"
        );
        // Include without a script is a diagnostic.
        let json = packages_json("[build]\ninclude = [\"generated.yev\"]\n", "");
        assert!(json.contains("no build script generates them"), "{json}");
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
