//! Real language-tool clients for the Studio: a persistent
//! `yevc lsp` session (definition / references / rename / hover /
//! diagnostics / completion from the compiler's own language
//! server, `src/lsp.rs`) and a persistent `yevc dap <file>`
//! session (the compiler's Debug Adapter Protocol host,
//! `src/debugger.rs`). Both speak Content-Length-framed JSON over
//! the child's stdin/stdout, exactly as an editor would; nothing
//! here re-implements symbol lookup or debugging in the Studio.
//!
//! Sessions are singletons held by `Studio` behind a mutex: one
//! editor buffer, one debuggee. A dead child is respawned once on
//! the next request and the failure is reported honestly if the
//! respawn also fails.

use crate::json::{self, Json};
use std::io::{BufRead, BufReader, Read, Write};
use std::path::{Path, PathBuf};
use std::process::{Child, ChildStdin, Command, Stdio};
use std::sync::mpsc::{channel, Receiver, RecvTimeoutError};
use std::time::{Duration, Instant};

const LSP_TIMEOUT: Duration = Duration::from_secs(15);
const DAP_TIMEOUT: Duration = Duration::from_secs(20);
/// How long start/continue/step wait for the next stop before
/// reporting the session as still running (poll/pause follow up).
const DAP_WAIT: Duration = Duration::from_secs(10);
const MAX_FRAME: usize = 16 * 1024 * 1024;

/// One framed-JSON child process (LSP or DAP transport).
struct FramedClient {
    child: Child,
    stdin: ChildStdin,
    inbox: Receiver<Result<Json, String>>,
    next_id: i64,
    /// Notifications/events received while waiting for responses,
    /// drained by the caller after each request.
    pending: Vec<Json>,
}

impl FramedClient {
    fn spawn(mut command: Command) -> Result<FramedClient, String> {
        command
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped());
        let program = command.get_program().to_string_lossy().to_string();
        let mut child = command
            .spawn()
            .map_err(|e| format!("cannot start {program}: {e}"))?;
        let stdin = child.stdin.take().ok_or("child has no stdin")?;
        let stdout = child.stdout.take().ok_or("child has no stdout")?;
        // Drain stderr so a chatty child never blocks on a full
        // pipe; the last lines are kept for error reports.
        if let Some(mut stderr) = child.stderr.take() {
            std::thread::spawn(move || {
                let mut buf = [0u8; 4096];
                loop {
                    match stderr.read(&mut buf) {
                        Ok(0) | Err(_) => break,
                        Ok(_) => {}
                    }
                }
            });
        }
        let (tx, inbox) = channel();
        std::thread::spawn(move || {
            let mut reader = BufReader::new(stdout);
            loop {
                match read_frame(&mut reader) {
                    Ok(Some(msg)) => {
                        if tx.send(Ok(msg)).is_err() {
                            break;
                        }
                    }
                    Ok(None) => {
                        let _ = tx.send(Err("tool process closed its output".into()));
                        break;
                    }
                    Err(e) => {
                        let _ = tx.send(Err(e));
                        break;
                    }
                }
            }
        });
        Ok(FramedClient {
            child,
            stdin,
            inbox,
            next_id: 0,
            pending: Vec::new(),
        })
    }

    fn send(&mut self, msg: &Json) -> Result<(), String> {
        let body = json::stringify(msg);
        write!(self.stdin, "Content-Length: {}\r\n\r\n{}", body.len(), body)
            .and_then(|_| self.stdin.flush())
            .map_err(|e| format!("cannot write to tool process: {e}"))
    }

    fn alive(&mut self) -> bool {
        matches!(self.child.try_wait(), Ok(None))
    }

    /// Read one message with a deadline; notifications/events are
    /// queued in `pending`, responses are returned to the caller
    /// of `request`.
    fn next_message(&mut self, deadline: Instant) -> Result<Json, String> {
        let wait = deadline.saturating_duration_since(Instant::now());
        match self.inbox.recv_timeout(wait) {
            Ok(Ok(msg)) => Ok(msg),
            Ok(Err(e)) => Err(e),
            Err(RecvTimeoutError::Timeout) => {
                Err("tool process did not answer in time".into())
            }
            Err(RecvTimeoutError::Disconnected) => {
                Err("tool process output ended".into())
            }
        }
    }

    /// Send a request and wait for its response, queueing any
    /// notifications/events that arrive first. `is_response`
    /// decides which message answers this request (LSP: matching
    /// `id`; DAP: matching `request_seq`).
    fn request(
        &mut self,
        build: impl FnOnce(i64) -> Json,
        is_response: impl Fn(&Json, i64) -> bool,
        timeout: Duration,
    ) -> Result<Json, String> {
        self.next_id += 1;
        let id = self.next_id;
        self.send(&build(id))?;
        let deadline = Instant::now() + timeout;
        loop {
            let msg = self.next_message(deadline)?;
            if is_response(&msg, id) {
                return Ok(msg);
            }
            self.pending.push(msg);
        }
    }

    /// Collect already-arrived notifications/events without
    /// blocking long (a short grace window for in-flight ones).
    fn drain(&mut self, grace: Duration) {
        let deadline = Instant::now() + grace;
        loop {
            let wait = deadline.saturating_duration_since(Instant::now());
            if wait.is_zero() {
                break;
            }
            match self.inbox.recv_timeout(wait) {
                Ok(Ok(msg)) => self.pending.push(msg),
                _ => break,
            }
        }
    }

    fn take_pending(&mut self) -> Vec<Json> {
        std::mem::take(&mut self.pending)
    }

    fn kill(&mut self) {
        let _ = self.child.kill();
        let _ = self.child.wait();
    }
}

impl Drop for FramedClient {
    fn drop(&mut self) {
        self.kill();
    }
}

fn read_frame(reader: &mut impl BufRead) -> Result<Option<Json>, String> {
    let mut content_length: Option<usize> = None;
    loop {
        let mut line = String::new();
        let n = reader
            .read_line(&mut line)
            .map_err(|e| format!("cannot read tool output: {e}"))?;
        if n == 0 {
            return Ok(None);
        }
        let line = line.trim_end_matches(['\r', '\n']);
        if line.is_empty() {
            break;
        }
        if let Some((name, value)) = line.split_once(':') {
            if name.trim().eq_ignore_ascii_case("content-length") {
                content_length = value.trim().parse().ok();
            }
        }
    }
    let len = content_length.ok_or("tool frame has no Content-Length")?;
    if len > MAX_FRAME {
        return Err(format!("tool frame is too large ({len} bytes)"));
    }
    let mut buf = vec![0u8; len];
    reader
        .read_exact(&mut buf)
        .map_err(|e| format!("cannot read tool frame body: {e}"))?;
    let text = String::from_utf8_lossy(&buf);
    json::parse(&text).map(Some).map_err(|e| format!("tool sent invalid JSON: {e}"))
}

fn temp_workspace(tag: &str) -> Result<PathBuf, String> {
    static COUNTER: std::sync::atomic::AtomicU64 = std::sync::atomic::AtomicU64::new(0);
    let n = COUNTER.fetch_add(1, std::sync::atomic::Ordering::SeqCst);
    let dir = std::env::temp_dir().join(format!(
        "yev-studio-{tag}-{}-{n}-{}",
        std::process::id(),
        std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .map(|d| d.as_nanos())
            .unwrap_or(0)
    ));
    std::fs::create_dir_all(&dir)
        .map_err(|e| format!("cannot create temp dir {}: {e}", dir.display()))?;
    Ok(dir)
}

fn path_to_uri(path: &Path) -> String {
    // Percent-encode everything outside the unreserved set and
    // the path separator, matching what the LSP server decodes.
    let mut uri = String::from("file://");
    for byte in path.to_string_lossy().bytes() {
        match byte {
            b'A'..=b'Z' | b'a'..=b'z' | b'0'..=b'9' | b'-' | b'_' | b'.' | b'~' | b'/' => {
                uri.push(byte as char)
            }
            _ => uri.push_str(&format!("%{byte:02X}")),
        }
    }
    uri
}

// ----------------------------------------------------------------
// LSP session (`yevc lsp`)
// ----------------------------------------------------------------

/// Persistent language-server session for the editor buffer.
/// The buffer lives at `<workspace>/main.yev` (written on every
/// sync so import resolution and diagnostics see the same file
/// the server was told about) and is opened once, then updated
/// with full-text `didChange` notifications.
pub struct LspSession {
    client: FramedClient,
    workspace: PathBuf,
    uri: String,
    version: i64,
    opened: bool,
    last_source: String,
    pub server_info: Json,
    pub capabilities: Json,
}

impl LspSession {
    pub fn start(yevc: &Path) -> Result<LspSession, String> {
        let workspace = temp_workspace("lsp")?;
        let file = workspace.join("main.yev");
        let uri = path_to_uri(&file);
        let mut cmd = Command::new(yevc);
        cmd.arg("lsp");
        let mut client = FramedClient::spawn(cmd)?;
        let root_uri = path_to_uri(&workspace);
        let response = client.request(
            |id| {
                Json::obj(vec![
                    ("jsonrpc", Json::str("2.0")),
                    ("id", Json::num(id)),
                    ("method", Json::str("initialize")),
                    (
                        "params",
                        Json::obj(vec![
                            ("processId", Json::Null),
                            ("rootUri", Json::str(root_uri.clone())),
                            (
                                "workspaceFolders",
                                Json::Arr(vec![Json::obj(vec![
                                    ("uri", Json::str(root_uri.clone())),
                                    ("name", Json::str("yev-studio")),
                                ])]),
                            ),
                            (
                                "capabilities",
                                Json::obj(vec![(
                                    "textDocument",
                                    Json::obj(vec![
                                        (
                                            "publishDiagnostics",
                                            Json::obj(vec![("relatedInformation", Json::Bool(true))]),
                                        ),
                                        (
                                            "diagnostic",
                                            Json::obj(vec![("dynamicRegistration", Json::Bool(false))]),
                                        ),
                                    ]),
                                )]),
                            ),
                            ("positionEncoding", Json::str("utf-16")),
                        ]),
                    ),
                ])
            },
            |msg, id| msg.get("id").and_then(Json::as_i64) == Some(id),
            LSP_TIMEOUT,
        )?;
        if let Some(error) = response.get("error") {
            return Err(format!(
                "yevc lsp initialize failed: {}",
                json::stringify(error)
            ));
        }
        let result = response.get("result").cloned().unwrap_or(Json::Null);
        let server_info = result.get("serverInfo").cloned().unwrap_or(Json::Null);
        let capabilities = result.get("capabilities").cloned().unwrap_or(Json::Null);
        client.send(&Json::obj(vec![
            ("jsonrpc", Json::str("2.0")),
            ("method", Json::str("initialized")),
            ("params", Json::obj(vec![])),
        ]))?;
        Ok(LspSession {
            client,
            workspace,
            uri,
            version: 0,
            opened: false,
            last_source: String::new(),
            server_info,
            capabilities,
        })
    }

    pub fn alive(&mut self) -> bool {
        self.client.alive()
    }

    /// Push the editor buffer to the server (didOpen once, then
    /// full-text didChange) and to disk, returning the
    /// publishDiagnostics notifications the server emitted.
    fn sync(&mut self, source: &str) -> Result<Vec<Json>, String> {
        if self.opened && source == self.last_source {
            return Ok(Vec::new());
        }
        let file = self.workspace.join("main.yev");
        std::fs::write(&file, source)
            .map_err(|e| format!("cannot write {}: {e}", file.display()))?;
        self.version += 1;
        let version = self.version;
        let uri = self.uri.clone();
        if !self.opened {
            self.client.send(&Json::obj(vec![
                ("jsonrpc", Json::str("2.0")),
                ("method", Json::str("textDocument/didOpen")),
                (
                    "params",
                    Json::obj(vec![(
                        "textDocument",
                        Json::obj(vec![
                            ("uri", Json::str(uri)),
                            ("languageId", Json::str("yev")),
                            ("version", Json::num(version)),
                            ("text", Json::str(source.to_string())),
                        ]),
                    )]),
                ),
            ]))?;
            self.opened = true;
        } else {
            self.client.send(&Json::obj(vec![
                ("jsonrpc", Json::str("2.0")),
                ("method", Json::str("textDocument/didChange")),
                (
                    "params",
                    Json::obj(vec![
                        (
                            "textDocument",
                            Json::obj(vec![
                                ("uri", Json::str(uri)),
                                ("version", Json::num(version)),
                            ]),
                        ),
                        (
                            "contentChanges",
                            Json::Arr(vec![Json::obj(vec![(
                                "text",
                                Json::str(source.to_string()),
                            )])]),
                        ),
                    ]),
                ),
            ]))?;
        }
        self.last_source = source.to_string();
        // Diagnostics are published synchronously by yevc lsp on
        // didOpen/didChange; a short grace window collects them.
        self.client.drain(Duration::from_millis(250));
        Ok(self
            .client
            .take_pending()
            .into_iter()
            .filter(|m| {
                m.get("method").and_then(Json::as_str)
                    == Some("textDocument/publishDiagnostics")
            })
            .collect())
    }

    fn request(&mut self, method: &str, params: Json) -> Result<Json, String> {
        let method_owned = method.to_string();
        let response = self.client.request(
            |id| {
                Json::obj(vec![
                    ("jsonrpc", Json::str("2.0")),
                    ("id", Json::num(id)),
                    ("method", Json::str(method_owned.clone())),
                    ("params", params.clone()),
                ])
            },
            |msg, id| msg.get("id").and_then(Json::as_i64) == Some(id),
            LSP_TIMEOUT,
        )?;
        if let Some(error) = response.get("error") {
            let message = error
                .get("message")
                .and_then(Json::as_str)
                .unwrap_or("language server error");
            return Err(message.to_string());
        }
        Ok(response.get("result").cloned().unwrap_or(Json::Null))
    }

    fn position_params(&self, line: i64, character: i64) -> Json {
        Json::obj(vec![
            (
                "textDocument",
                Json::obj(vec![("uri", Json::str(self.uri.clone()))]),
            ),
            (
                "position",
                Json::obj(vec![
                    ("line", Json::num(line.max(0))),
                    ("character", Json::num(character.max(0))),
                ]),
            ),
        ])
    }

    /// One editor query against the real server. `action` is one
    /// of definition|declaration|typeDefinition|implementation|
    /// hover|references|prepareRename|rename|diagnostics|
    /// completion|documentSymbol|signatureHelp|formatting.
    /// Positions are LSP positions: 0-based line, UTF-16 column.
    /// Returns (result, publishDiagnostics notifications).
    pub fn query(
        &mut self,
        source: &str,
        action: &str,
        line: i64,
        character: i64,
        new_name: Option<&str>,
    ) -> Result<(Json, Vec<Json>), String> {
        let published = self.sync(source)?;
        let result = match action {
            "definition" | "declaration" | "typeDefinition" | "implementation" | "hover"
            | "prepareRename" | "completion" | "signatureHelp" => {
                let method = format!("textDocument/{action}");
                self.request(&method, self.position_params(line, character))?
            }
            "references" => {
                let mut params = match self.position_params(line, character) {
                    Json::Obj(pairs) => pairs,
                    _ => unreachable!(),
                };
                params.push((
                    "context".into(),
                    Json::obj(vec![("includeDeclaration", Json::Bool(true))]),
                ));
                self.request("textDocument/references", Json::Obj(params))?
            }
            "rename" => {
                let new_name = new_name.ok_or("rename needs a newName")?;
                let mut params = match self.position_params(line, character) {
                    Json::Obj(pairs) => pairs,
                    _ => unreachable!(),
                };
                params.push(("newName".into(), Json::str(new_name.to_string())));
                self.request("textDocument/rename", Json::Obj(params))?
            }
            "diagnostics" => self.request(
                "textDocument/diagnostic",
                Json::obj(vec![(
                    "textDocument",
                    Json::obj(vec![("uri", Json::str(self.uri.clone()))]),
                )]),
            )?,
            "documentSymbol" => self.request(
                "textDocument/documentSymbol",
                Json::obj(vec![(
                    "textDocument",
                    Json::obj(vec![("uri", Json::str(self.uri.clone()))]),
                )]),
            )?,
            "formatting" => self.request(
                "textDocument/formatting",
                Json::obj(vec![
                    (
                        "textDocument",
                        Json::obj(vec![("uri", Json::str(self.uri.clone()))]),
                    ),
                    (
                        "options",
                        Json::obj(vec![
                            ("tabSize", Json::num(4)),
                            ("insertSpaces", Json::Bool(true)),
                        ]),
                    ),
                ]),
            )?,
            other => return Err(format!("unknown LSP action `{other}`")),
        };
        // Any diagnostics published while the request ran ride
        // along with the ones from the sync.
        let mut all = published;
        all.extend(self.client.take_pending().into_iter().filter(|m| {
            m.get("method").and_then(Json::as_str)
                == Some("textDocument/publishDiagnostics")
        }));
        Ok((result, all))
    }

    pub fn shutdown(&mut self) {
        let _ = self.request("shutdown", Json::Null);
        let _ = self.client.send(&Json::obj(vec![
            ("jsonrpc", Json::str("2.0")),
            ("method", Json::str("exit")),
        ]));
        self.client.kill();
    }
}

impl Drop for LspSession {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.workspace);
    }
}

// ----------------------------------------------------------------
// DAP session (`yevc dap <file>`)
// ----------------------------------------------------------------

/// A live debug session against the real DAP adapter. The
/// debuggee keeps running (paused at a breakpoint) between Studio
/// API calls; continue/step/next/stepOut release it and wait for
/// the next stopped/terminated event. No replay: state shown is
/// the paused program's actual state.
pub struct DapSession {
    client: FramedClient,
    workspace: PathBuf,
    file: PathBuf,
    pub breakpoints: Vec<Json>,
    pub function_breakpoints: Vec<Json>,
    pub output: String,
    pub state: String, // "paused" | "running" | "exited" | "terminated"
    pub stop_reason: String,
    pub exit_code: Option<i64>,
    thread_id: i64,
}

impl DapSession {
    /// Start: write the buffer, spawn `yevc dap`, initialize,
    /// launch, set line + function breakpoints, configurationDone,
    /// then wait for the first stop (or exit).
    pub fn start(
        yevc: &Path,
        source: &str,
        line_breakpoints: &[i64],
        function_breakpoints: &[String],
        stop_on_entry: bool,
        args: &[String],
    ) -> Result<DapSession, String> {
        let workspace = temp_workspace("dap")?;
        let file = workspace.join("main.yev");
        std::fs::write(&file, source)
            .map_err(|e| format!("cannot write {}: {e}", file.display()))?;
        let mut cmd = Command::new(yevc);
        cmd.arg("dap").arg(&file);
        if !args.is_empty() {
            cmd.arg("--").args(args);
        }
        let client = FramedClient::spawn(cmd)?;
        let mut session = DapSession {
            client,
            workspace,
            file,
            breakpoints: Vec::new(),
            function_breakpoints: Vec::new(),
            output: String::new(),
            state: "running".into(),
            stop_reason: String::new(),
            exit_code: None,
            thread_id: 1,
        };
        let init = session.request("initialize", Json::obj(vec![
            ("adapterID", Json::str("yev")),
            ("pathFormat", Json::str("path")),
            ("linesStartAt1", Json::Bool(true)),
            ("columnsStartAt1", Json::Bool(true)),
            ("supportsVariableType", Json::Bool(true)),
        ]))?;
        let _ = init;
        session.request(
            "launch",
            Json::obj(vec![
                ("program", Json::str(session.file.to_string_lossy().to_string())),
                ("stopOnEntry", Json::Bool(stop_on_entry)),
            ]),
        )?;
        {
            let bps: Vec<Json> = line_breakpoints
                .iter()
                .map(|line| Json::obj(vec![("line", Json::num(*line))]))
                .collect();
            let body = session.request(
                "setBreakpoints",
                Json::obj(vec![
                    (
                        "source",
                        Json::obj(vec![(
                            "path",
                            Json::str(session.file.to_string_lossy().to_string()),
                        )]),
                    ),
                    ("breakpoints", Json::Arr(bps)),
                ]),
            )?;
            session.breakpoints = body
                .get("breakpoints")
                .and_then(Json::as_arr)
                .map(|a| a.to_vec())
                .unwrap_or_default();
        }
        if !function_breakpoints.is_empty() {
            let bps: Vec<Json> = function_breakpoints
                .iter()
                .map(|name| Json::obj(vec![("name", Json::str(name.clone()))]))
                .collect();
            let body = session.request(
                "setFunctionBreakpoints",
                Json::obj(vec![("breakpoints", Json::Arr(bps))]),
            )?;
            session.function_breakpoints = body
                .get("breakpoints")
                .and_then(Json::as_arr)
                .map(|a| a.to_vec())
                .unwrap_or_default();
        }
        session.request("configurationDone", Json::obj(vec![]))?;
        session.wait_for_stop(DAP_WAIT)?;
        Ok(session)
    }

    fn request(&mut self, command: &str, arguments: Json) -> Result<Json, String> {
        let command_owned = command.to_string();
        let response = self.client.request(
            |seq| {
                Json::obj(vec![
                    ("seq", Json::num(seq)),
                    ("type", Json::str("request")),
                    ("command", Json::str(command_owned.clone())),
                    ("arguments", arguments.clone()),
                ])
            },
            |msg, seq| msg.get("request_seq").and_then(Json::as_i64) == Some(seq),
            DAP_TIMEOUT,
        )?;
        self.absorb_events();
        if response.get("success").and_then(Json::as_bool) == Some(false) {
            let message = response
                .get("message")
                .and_then(Json::as_str)
                .map(|s| s.to_string())
                .or_else(|| {
                    response
                        .get("body")
                        .and_then(|b| b.get("error"))
                        .and_then(|e| e.get("format"))
                        .and_then(Json::as_str)
                        .map(|s| s.to_string())
                })
                .unwrap_or_else(|| format!("DAP {command} failed"));
            return Err(message);
        }
        Ok(response.get("body").cloned().unwrap_or(Json::Null))
    }

    /// Fold queued events into session state (output, stopped,
    /// exited, terminated). Returns true when a stop/exit event
    /// was seen.
    fn absorb_events(&mut self) -> bool {
        let mut settled = false;
        for msg in self.client.take_pending() {
            if msg.get("type").and_then(Json::as_str) != Some("event") {
                continue;
            }
            let body = msg.get("body").cloned().unwrap_or(Json::Null);
            match msg.get("event").and_then(Json::as_str) {
                Some("output") => {
                    if let Some(text) = body.get("output").and_then(Json::as_str) {
                        if self.output.len() < 256 * 1024 {
                            self.output.push_str(text);
                        }
                    }
                }
                Some("stopped") => {
                    self.state = "paused".into();
                    self.stop_reason = body
                        .get("reason")
                        .and_then(Json::as_str)
                        .unwrap_or("")
                        .to_string();
                    if let Some(tid) = body.get("threadId").and_then(Json::as_i64) {
                        self.thread_id = tid;
                    }
                    settled = true;
                }
                Some("continued") => {
                    self.state = "running".into();
                }
                Some("exited") => {
                    self.exit_code = body.get("exitCode").and_then(Json::as_i64);
                    if self.state != "terminated" {
                        self.state = "exited".into();
                    }
                    settled = true;
                }
                Some("terminated") => {
                    if self.state != "exited" {
                        self.state = "terminated".into();
                    }
                    settled = true;
                }
                _ => {}
            }
        }
        settled
    }

    /// Wait until the debuggee stops or exits. A program that
    /// runs long without hitting a breakpoint reports "running"
    /// instead of blocking the Studio forever; the session stays
    /// alive and `poll`/`pause` can follow up.
    fn wait_for_stop(&mut self, timeout: Duration) -> Result<(), String> {
        if self.absorb_events() && self.state != "running" {
            return Ok(());
        }
        let deadline = Instant::now() + timeout;
        loop {
            if Instant::now() >= deadline {
                self.state = "running".into();
                return Ok(());
            }
            match self.client.next_message(deadline) {
                Ok(msg) => {
                    self.client.pending.push(msg);
                    if self.absorb_events() && self.state != "running" {
                        return Ok(());
                    }
                }
                Err(_) => {
                    // Adapter ended (program exited and the host
                    // closed): that is a settled session, not an
                    // error, when we already saw exit/terminate.
                    if self.state == "exited" || self.state == "terminated" {
                        return Ok(());
                    }
                    self.state = "terminated".into();
                    return Ok(());
                }
            }
        }
    }

    /// Non-blocking refresh: fold any events that already arrived.
    pub fn poll(&mut self) {
        self.client.drain(Duration::from_millis(30));
        self.absorb_events();
    }

    pub fn alive(&mut self) -> bool {
        self.client.alive()
    }

    /// continue | next | stepIn | stepOut | pause, then wait for
    /// the next stop/exit.
    pub fn control(&mut self, action: &str) -> Result<(), String> {
        if self.state == "exited" || self.state == "terminated" {
            return Err(format!("debug session already {}", self.state));
        }
        self.request(
            action,
            Json::obj(vec![("threadId", Json::num(self.thread_id))]),
        )?;
        self.state = "running".into();
        self.wait_for_stop(DAP_WAIT)
    }

    /// Replace line breakpoints mid-session (DAP setBreakpoints).
    pub fn set_breakpoints(&mut self, lines: &[i64]) -> Result<(), String> {
        let bps: Vec<Json> = lines
            .iter()
            .map(|line| Json::obj(vec![("line", Json::num(*line))]))
            .collect();
        let body = self.request(
            "setBreakpoints",
            Json::obj(vec![
                (
                    "source",
                    Json::obj(vec![(
                        "path",
                        Json::str(self.file.to_string_lossy().to_string()),
                    )]),
                ),
                ("breakpoints", Json::Arr(bps)),
            ]),
        )?;
        self.breakpoints = body
            .get("breakpoints")
            .and_then(Json::as_arr)
            .map(|a| a.to_vec())
            .unwrap_or_default();
        Ok(())
    }

    /// Paused-state snapshot from the adapter itself: threads,
    /// stackTrace, scopes + variables of the top frame.
    pub fn snapshot(&mut self) -> Json {
        let mut frames = Json::Arr(vec![]);
        let mut variables = Json::Arr(vec![]);
        let mut threads = Json::Arr(vec![]);
        if self.state == "paused" {
            if let Ok(body) = self.request("threads", Json::obj(vec![])) {
                threads = body.get("threads").cloned().unwrap_or(Json::Arr(vec![]));
                if let Some(first) = threads.as_arr().and_then(|a| a.first()) {
                    if let Some(tid) = first.get("id").and_then(Json::as_i64) {
                        self.thread_id = tid;
                    }
                }
            }
            if let Ok(body) = self.request(
                "stackTrace",
                Json::obj(vec![("threadId", Json::num(self.thread_id))]),
            ) {
                frames = body
                    .get("stackFrames")
                    .cloned()
                    .unwrap_or(Json::Arr(vec![]));
            }
            if let Some(frame_id) = frames
                .as_arr()
                .and_then(|a| a.first())
                .and_then(|f| f.get("id"))
                .and_then(Json::as_i64)
            {
                if let Ok(body) = self
                    .request("scopes", Json::obj(vec![("frameId", Json::num(frame_id))]))
                {
                    if let Some(reference) = body
                        .get("scopes")
                        .and_then(Json::as_arr)
                        .and_then(|a| a.first())
                        .and_then(|s| s.get("variablesReference"))
                        .and_then(Json::as_i64)
                    {
                        if let Ok(vars) = self.request(
                            "variables",
                            Json::obj(vec![("variablesReference", Json::num(reference))]),
                        ) {
                            variables = vars
                                .get("variables")
                                .cloned()
                                .unwrap_or(Json::Arr(vec![]));
                        }
                    }
                }
            }
        }
        // Present source paths as the editor buffer name.
        let frames = match frames {
            Json::Arr(items) => Json::Arr(
                items
                    .into_iter()
                    .map(|frame| match frame {
                        Json::Obj(pairs) => Json::Obj(
                            pairs
                                .into_iter()
                                .map(|(k, v)| {
                                    if k == "source" {
                                        (
                                            k,
                                            Json::obj(vec![
                                                ("name", Json::str("main.yev")),
                                                ("path", Json::str("main.yev")),
                                            ]),
                                        )
                                    } else {
                                        (k, v)
                                    }
                                })
                                .collect(),
                        ),
                        other => other,
                    })
                    .collect(),
            ),
            other => other,
        };
        Json::obj(vec![
            ("state", Json::str(self.state.clone())),
            ("stop_reason", Json::str(self.stop_reason.clone())),
            (
                "exit_code",
                self.exit_code.map(Json::num).unwrap_or(Json::Null),
            ),
            ("thread_id", Json::num(self.thread_id)),
            ("threads", threads),
            ("stack_frames", frames),
            ("variables", variables),
            ("breakpoints", Json::Arr(self.breakpoints.clone())),
            (
                "function_breakpoints",
                Json::Arr(self.function_breakpoints.clone()),
            ),
            ("output", Json::str(self.output.clone())),
        ])
    }

    pub fn evaluate(&mut self, expression: &str) -> Result<Json, String> {
        // Evaluate in the top frame when paused.
        let mut arguments = vec![
            ("expression", Json::str(expression.to_string())),
            ("context", Json::str("repl")),
        ];
        if self.state == "paused" {
            if let Ok(body) = self.request(
                "stackTrace",
                Json::obj(vec![("threadId", Json::num(self.thread_id))]),
            ) {
                if let Some(frame_id) = body
                    .get("stackFrames")
                    .and_then(Json::as_arr)
                    .and_then(|a| a.first())
                    .and_then(|f| f.get("id"))
                    .and_then(Json::as_i64)
                {
                    arguments.push(("frameId", Json::num(frame_id)));
                }
            }
        }
        self.request("evaluate", Json::obj(arguments))
    }

    pub fn set_variable(&mut self, name: &str, value: &str) -> Result<Json, String> {
        // variablesReference of the top frame's Locals scope.
        let stack = self.request(
            "stackTrace",
            Json::obj(vec![("threadId", Json::num(self.thread_id))]),
        )?;
        let frame_id = stack
            .get("stackFrames")
            .and_then(Json::as_arr)
            .and_then(|a| a.first())
            .and_then(|f| f.get("id"))
            .and_then(Json::as_i64)
            .ok_or("no stack frame to set a variable in")?;
        let scopes = self.request(
            "scopes",
            Json::obj(vec![("frameId", Json::num(frame_id))]),
        )?;
        let reference = scopes
            .get("scopes")
            .and_then(Json::as_arr)
            .and_then(|a| a.first())
            .and_then(|s| s.get("variablesReference"))
            .and_then(Json::as_i64)
            .ok_or("no locals scope")?;
        self.request(
            "setVariable",
            Json::obj(vec![
                ("variablesReference", Json::num(reference)),
                ("name", Json::str(name.to_string())),
                ("value", Json::str(value.to_string())),
            ]),
        )
    }

    pub fn disconnect(&mut self) {
        let _ = self.request(
            "disconnect",
            Json::obj(vec![("terminateDebuggee", Json::Bool(true))]),
        );
        self.client.kill();
        self.state = "terminated".into();
    }
}

impl Drop for DapSession {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.workspace);
    }
}
