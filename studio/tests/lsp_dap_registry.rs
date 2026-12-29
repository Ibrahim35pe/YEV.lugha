//! End-to-end tests for the Studio's real language tools:
//! `/api/lsp` against the persistent `yevc lsp` session
//! (definition / hover / references / rename / diagnostics),
//! `/api/dap` against a live `yevc dap` session (breakpoint
//! stop, variables, evaluate, step, continue — no replay), and
//! `/api/registry` against the local registry directory through
//! the compiler's own publish/search/yank/audit commands plus a
//! local-CA TLS serve (`yevc registry serve`) verified with the
//! compiler's own HTTPS client. Skipped with a note when yevc
//! is not built; the TLS part also needs the openssl CLI.

use std::io::{Read, Write};
use std::net::TcpStream;
use std::path::PathBuf;
use yev_studio::json::{self, Json};
use yev_studio::{App, Config};

struct Server {
    addr: std::net::SocketAddr,
    registry_dir: PathBuf,
}

fn temp_dir(tag: &str) -> PathBuf {
    let dir = std::env::temp_dir().join(format!(
        "yev-studio-tools-test-{tag}-{}-{}",
        std::process::id(),
        std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .unwrap()
            .as_nanos()
    ));
    std::fs::create_dir_all(&dir).unwrap();
    dir
}

fn yevc_path() -> PathBuf {
    if let Ok(env) = std::env::var("YEVC") {
        return PathBuf::from(env);
    }
    PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../target/debug/yevc")
}

fn start() -> Option<Server> {
    if !yevc_path().is_file() {
        eprintln!(
            "skipping LSP/DAP/registry test: yevc not built at {}",
            yevc_path().display()
        );
        return None;
    }
    let registry_dir = temp_dir("registry");
    let listener = std::net::TcpListener::bind("127.0.0.1:0").unwrap();
    let addr = listener.local_addr().unwrap();
    let app = App::new(Config {
        registry_dir: Some(registry_dir.clone()),
        token: None,
        allow_anonymous_publish: false,
        yevc: yevc_path(),
        allowed_hosts: vec![],
    });
    std::thread::spawn(move || yev_studio::serve(listener, app));
    Some(Server { addr, registry_dir })
}

fn post(server: &Server, path: &str, body: &Json) -> (u16, Json) {
    let text = json::stringify(body);
    let mut stream = TcpStream::connect(server.addr).unwrap();
    stream
        .write_all(
            format!(
                "POST {path} HTTP/1.1\r\nHost: localhost\r\nContent-Type: application/json\r\n\
                 Content-Length: {}\r\nConnection: close\r\n\r\n{text}",
                text.len()
            )
            .as_bytes(),
        )
        .unwrap();
    let mut response = String::new();
    stream.read_to_string(&mut response).unwrap();
    let status: u16 = response
        .lines()
        .next()
        .and_then(|l| l.split_whitespace().nth(1))
        .and_then(|s| s.parse().ok())
        .unwrap_or(0);
    let body = response.split_once("\r\n\r\n").map(|(_, b)| b).unwrap_or("");
    (status, json::parse(body).unwrap_or(Json::Null))
}

const SRC: &str = "fn add(a: Int, b: Int) -> Int {\n    let total = a + b;\n    return total;\n}\nfn main() -> Int {\n    let result = add(2, 3);\n    println(result);\n    return 0;\n}\n";

fn lsp(server: &Server, action: &str, line: i64, character: i64) -> (u16, Json) {
    post(
        server,
        "/api/lsp",
        &Json::obj(vec![
            ("source", Json::str(SRC)),
            ("action", Json::str(action)),
            ("line", Json::num(line)),
            ("character", Json::num(character)),
        ]),
    )
}

#[test]
fn lsp_definition_hover_references_rename_diagnostics() {
    let Some(server) = start() else { return };

    let (status, body) = lsp(&server, "definition", 5, 18);
    assert_eq!(status, 200, "{body:?}");
    assert_eq!(
        body.get("server").and_then(|s| s.get("name")).and_then(Json::as_str),
        Some("yev-lsp")
    );
    let range = body
        .get("result")
        .and_then(|r| r.get("range"))
        .expect("definition range");
    assert_eq!(
        range.get("start").and_then(|s| s.get("line")).and_then(Json::as_i64),
        Some(0)
    );
    assert_eq!(
        range
            .get("start")
            .and_then(|s| s.get("character"))
            .and_then(Json::as_i64),
        Some(3)
    );

    let (status, body) = lsp(&server, "hover", 5, 18);
    assert_eq!(status, 200, "{body:?}");
    let hover = body
        .get("result")
        .and_then(|r| r.get("contents"))
        .and_then(|c| c.get("value"))
        .and_then(Json::as_str)
        .unwrap_or("");
    assert!(hover.contains("fn add(a: Int, b: Int) -> Int"), "{hover}");

    let (status, body) = lsp(&server, "references", 0, 4);
    assert_eq!(status, 200, "{body:?}");
    assert_eq!(
        body.get("result").and_then(Json::as_arr).map(|a| a.len()),
        Some(2)
    );

    // Rename returns the server's exact WorkspaceEdit (2 edits),
    // and an invalid rename is the server's own error.
    let (status, body) = post(
        &server,
        "/api/lsp",
        &Json::obj(vec![
            ("source", Json::str(SRC)),
            ("action", Json::str("rename")),
            ("line", Json::num(5)),
            ("character", Json::num(18)),
            ("newName", Json::str("sum")),
        ]),
    );
    assert_eq!(status, 200, "{body:?}");
    let changes = body
        .get("result")
        .and_then(|r| r.get("changes"))
        .expect("rename changes");
    let edits = match changes {
        Json::Obj(pairs) => pairs
            .iter()
            .filter_map(|(_, v)| v.as_arr())
            .map(|a| a.len())
            .sum::<usize>(),
        _ => 0,
    };
    assert_eq!(edits, 2, "{changes:?}");

    let (status, body) = post(
        &server,
        "/api/lsp",
        &Json::obj(vec![
            ("source", Json::str(SRC)),
            ("action", Json::str("rename")),
            ("line", Json::num(5)),
            ("character", Json::num(18)),
            ("newName", Json::str("main")),
        ]),
    );
    assert_eq!(status, 422, "{body:?}");

    // Diagnostics: clean buffer, then a real error with code.
    let (status, body) = lsp(&server, "diagnostics", 0, 0);
    assert_eq!(status, 200, "{body:?}");
    assert_eq!(
        body.get("diagnostics").and_then(Json::as_arr).map(|a| a.len()),
        Some(0)
    );
    let (status, body) = post(
        &server,
        "/api/lsp",
        &Json::obj(vec![
            (
                "source",
                Json::str("fn main() -> Int {\n    let x = undefined_name + 1;\n    return 0;\n}\n"),
            ),
            ("action", Json::str("diagnostics")),
            ("line", Json::num(0)),
            ("character", Json::num(0)),
        ]),
    );
    assert_eq!(status, 200, "{body:?}");
    let diags = body.get("diagnostics").and_then(Json::as_arr).unwrap();
    assert_eq!(diags.len(), 1, "{diags:?}");
    assert_eq!(diags[0].get("code").and_then(Json::as_str), Some("E101"));
    assert_eq!(diags[0].get("line").and_then(Json::as_i64), Some(2));
    assert_eq!(
        diags[0].get("source").and_then(Json::as_str),
        Some("yevc lsp")
    );
}

#[test]
fn dap_live_session_breakpoint_step_continue() {
    let Some(server) = start() else { return };
    let dap = |body: Json| post(&server, "/api/dap", &body);

    let (status, body) = dap(Json::obj(vec![
        ("action", Json::str("start")),
        ("source", Json::str(SRC)),
        ("breakpoints", Json::Arr(vec![Json::num(2)])),
    ]));
    assert_eq!(status, 200, "{body:?}");
    let session = body.get("session").expect("session");
    assert_eq!(session.get("state").and_then(Json::as_str), Some("paused"));
    assert_eq!(
        session.get("stop_reason").and_then(Json::as_str),
        Some("breakpoint")
    );
    let frames = session.get("stack_frames").and_then(Json::as_arr).unwrap();
    assert_eq!(frames.len(), 2, "{frames:?}");
    assert_eq!(frames[0].get("name").and_then(Json::as_str), Some("add"));
    assert_eq!(frames[0].get("line").and_then(Json::as_i64), Some(2));
    let vars = session.get("variables").and_then(Json::as_arr).unwrap();
    assert!(
        vars.iter().any(|v| v.get("name").and_then(Json::as_str) == Some("a")
            && v.get("value").and_then(Json::as_str) == Some("2")),
        "{vars:?}"
    );

    let (status, body) = dap(Json::obj(vec![
        ("action", Json::str("evaluate")),
        ("expression", Json::str("a + b")),
    ]));
    assert_eq!(status, 200, "{body:?}");
    assert_eq!(
        body.get("evaluation")
            .and_then(|e| e.get("result"))
            .and_then(Json::as_str),
        Some("5")
    );

    // Step over in the same live session: total appears.
    let (status, body) = dap(Json::obj(vec![("action", Json::str("next"))]));
    assert_eq!(status, 200, "{body:?}");
    let session = body.get("session").unwrap();
    assert_eq!(session.get("state").and_then(Json::as_str), Some("paused"));
    let vars = session.get("variables").and_then(Json::as_arr).unwrap();
    assert!(
        vars.iter().any(|v| v.get("name").and_then(Json::as_str) == Some("total")
            && v.get("value").and_then(Json::as_str) == Some("5")),
        "{vars:?}"
    );

    let (status, body) = dap(Json::obj(vec![("action", Json::str("continue"))]));
    assert_eq!(status, 200, "{body:?}");
    let session = body.get("session").unwrap();
    assert_eq!(session.get("state").and_then(Json::as_str), Some("exited"));
    assert_eq!(session.get("exit_code").and_then(Json::as_i64), Some(0));
    assert_eq!(session.get("output").and_then(Json::as_str), Some("5\n"));

    let (status, body) = dap(Json::obj(vec![("action", Json::str("stop"))]));
    assert_eq!(status, 200, "{body:?}");
    assert_eq!(
        body.get("session")
            .and_then(|s| s.get("state"))
            .and_then(Json::as_str),
        Some("none")
    );
}

#[test]
fn registry_publish_search_install_yank_audit_and_local_tls() {
    let Some(server) = start() else { return };
    let reg = |body: Json| post(&server, "/api/registry", &body);

    let (status, body) = reg(Json::obj(vec![
        ("action", Json::str("publish")),
        ("name", Json::str("mathx")),
        ("version", Json::str("1.2.0")),
        ("description", Json::str("Math helpers")),
        ("license", Json::str("MIT")),
        ("source", Json::str("fn quad(n: Int) -> Int { return n * 4; }\n")),
    ]));
    assert_eq!(status, 200, "{body:?}");
    assert_eq!(body.get("ok").and_then(Json::as_bool), Some(true));

    // Immutable: republishing the same version fails.
    let (status, _) = reg(Json::obj(vec![
        ("action", Json::str("publish")),
        ("name", Json::str("mathx")),
        ("version", Json::str("1.2.0")),
        ("source", Json::str("fn quad(n: Int) -> Int { return n * 4; }\n")),
    ]));
    assert_eq!(status, 422);

    let (status, body) = reg(Json::obj(vec![
        ("action", Json::str("search")),
        ("query", Json::str("mathx")),
        ("manifest", Json::str("[dependencies]\n")),
    ]));
    assert_eq!(status, 200, "{body:?}");
    let packages = body.get("packages").and_then(Json::as_arr).unwrap();
    let mathx = packages
        .iter()
        .find(|p| p.get("name").and_then(Json::as_str) == Some("mathx"))
        .expect("mathx in search");
    assert_eq!(
        mathx.get("source").and_then(Json::as_str),
        Some("local-registry")
    );
    assert_eq!(mathx.get("version").and_then(Json::as_str), Some("1.2.0"));
    assert_eq!(
        mathx.get("description").and_then(Json::as_str),
        Some("Math helpers")
    );

    let (status, body) = reg(Json::obj(vec![
        ("action", Json::str("install")),
        ("name", Json::str("mathx")),
        ("manifest", Json::str("[dependencies]\n")),
    ]));
    assert_eq!(status, 200, "{body:?}");
    assert!(
        body.get("manifest")
            .and_then(Json::as_str)
            .unwrap_or("")
            .contains("mathx = \"^1.2.0\""),
        "{body:?}"
    );

    // Yank hides it from resolution and blocks install; unyank
    // restores it; the audit chain verifies.
    let (status, _) = reg(Json::obj(vec![
        ("action", Json::str("yank")),
        ("name", Json::str("mathx")),
        ("version", Json::str("1.2.0")),
    ]));
    assert_eq!(status, 200);
    let (status, _) = reg(Json::obj(vec![
        ("action", Json::str("install")),
        ("name", Json::str("mathx")),
        ("manifest", Json::str("[dependencies]\n")),
    ]));
    assert_eq!(status, 409);
    let (status, _) = reg(Json::obj(vec![
        ("action", Json::str("unyank")),
        ("name", Json::str("mathx")),
        ("version", Json::str("1.2.0")),
    ]));
    assert_eq!(status, 200);
    let (status, body) = reg(Json::obj(vec![("action", Json::str("audit"))]));
    assert_eq!(status, 200, "{body:?}");
    assert!(
        body.get("stdout")
            .and_then(Json::as_str)
            .unwrap_or("")
            .contains("hash chain verified"),
        "{body:?}"
    );

    // Local TLS: CA + leaf generated locally, served by the real
    // `yevc registry serve`, read back by the compiler's own
    // HTTPS client with the CA pinned (no skip-verify).
    if std::process::Command::new("openssl")
        .arg("version")
        .output()
        .is_err()
    {
        eprintln!("skipping TLS registry part: openssl CLI not available");
        return;
    }
    let (status, body) = reg(Json::obj(vec![("action", Json::str("tls-start"))]));
    assert_eq!(status, 200, "{body:?}");
    let tls = body.get("tls").expect("tls status");
    assert_eq!(tls.get("running").and_then(Json::as_bool), Some(true));
    assert_eq!(tls.get("self_signed").and_then(Json::as_bool), Some(true));
    let url = tls.get("url").and_then(Json::as_str).unwrap().to_string();
    let ca = tls.get("ca_file").and_then(Json::as_str).unwrap().to_string();
    assert!(url.starts_with("https://127.0.0.1:"), "{url}");

    let output = std::process::Command::new(yevc_path())
        .args(["registry", "search", &url, "mathx"])
        .env("YEV_REGISTRY_CA_FILE", &ca)
        .output()
        .unwrap();
    assert!(
        output.status.success(),
        "yevc https search failed: {}",
        String::from_utf8_lossy(&output.stderr)
    );
    assert!(
        String::from_utf8_lossy(&output.stdout).contains("\"mathx\""),
        "{}",
        String::from_utf8_lossy(&output.stdout)
    );

    let (status, body) = reg(Json::obj(vec![("action", Json::str("tls-stop"))]));
    assert_eq!(status, 200, "{body:?}");
    assert_eq!(
        body.get("tls")
            .and_then(|t| t.get("running"))
            .and_then(Json::as_bool),
        Some(false)
    );
    let _ = std::fs::remove_dir_all(&server.registry_dir);
}
