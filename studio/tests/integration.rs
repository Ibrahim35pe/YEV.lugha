//! End-to-end tests over real HTTP sockets: registry publish /
//! metadata / download with integrity hashes, auth, traversal and
//! secret protection, and the Studio check/format/run API against
//! the real yevc binary (skipped with a note if it is not built).

use std::io::{Read, Write};
use std::net::TcpStream;
use std::path::PathBuf;
use yev_studio::hash::sha256_hex;
use yev_studio::{App, Config};

struct Server {
    addr: std::net::SocketAddr,
    registry_dir: PathBuf,
}

fn temp_dir(tag: &str) -> PathBuf {
    let dir = std::env::temp_dir().join(format!(
        "yev-studio-test-{tag}-{}-{}",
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

fn start(token: Option<&str>) -> Server {
    let registry_dir = temp_dir("registry");
    let listener = std::net::TcpListener::bind("127.0.0.1:0").unwrap();
    let addr = listener.local_addr().unwrap();
    let app = App::new(Config {
        registry_dir: Some(registry_dir.clone()),
        token: token.map(str::to_string),
        allow_anonymous_publish: false,
        yevc: yevc_path(),
        allowed_hosts: vec![],
    });
    std::thread::spawn(move || yev_studio::serve(listener, app));
    Server { addr, registry_dir }
}

fn request(server: &Server, raw: &str) -> (u16, String) {
    let mut stream = TcpStream::connect(server.addr).unwrap();
    stream.write_all(raw.as_bytes()).unwrap();
    let mut response = String::new();
    stream.read_to_string(&mut response).unwrap();
    let status: u16 = response
        .lines()
        .next()
        .and_then(|l| l.split_whitespace().nth(1))
        .and_then(|s| s.parse().ok())
        .unwrap_or(0);
    let body = response
        .split_once("\r\n\r\n")
        .map(|(_, b)| b.to_string())
        .unwrap_or_default();
    (status, body)
}

fn get(server: &Server, path: &str) -> (u16, String) {
    request(
        server,
        &format!("GET {path} HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n"),
    )
}

fn post_json(server: &Server, path: &str, body: &str, token: Option<&str>) -> (u16, String) {
    let auth = token
        .map(|t| format!("Authorization: Bearer {t}\r\n"))
        .unwrap_or_default();
    request(
        server,
        &format!(
            "POST {path} HTTP/1.1\r\nHost: localhost\r\nContent-Type: application/json\r\n\
             Content-Length: {}\r\n{auth}Connection: close\r\n\r\n{body}",
            body.len()
        ),
    )
}

const LIB: &str = "import \"helper.yev\";\nfn quad(n: Int) -> Int { return triple(n) + n; }\n";
const HELPER: &str = "fn triple(n: Int) -> Int { return n * 3; }\n";

fn publish_body() -> String {
    format!(
        "{{\"name\":\"mathx\",\"version\":\"1.2.0\",\"entry\":\"src/lib.yev\",\"files\":[\
         {{\"path\":\"src/lib.yev\",\"content_base64\":\"{}\"}},\
         {{\"path\":\"src/helper.yev\",\"content_base64\":\"{}\"}},\
         {{\"path\":\"yev.toml\",\"content_base64\":\"{}\"}}]}}",
        yev_studio::base64::encode(LIB.as_bytes()),
        yev_studio::base64::encode(HELPER.as_bytes()),
        yev_studio::base64::encode(b"[package]\nname = \"mathx\"\n")
    )
}

#[test]
fn registry_publish_metadata_download_and_protections() {
    let server = start(Some("s3cret-token"));

    // DNS rebinding: attacker Host is refused before routing.
    let (status, _) = request(
        &server,
        "POST /api/run HTTP/1.1\r\nHost: evil.example\r\nOrigin: http://evil.example\r\nContent-Type: application/json\r\nContent-Length: 2\r\nConnection: close\r\n\r\n{}",
    );
    assert_eq!(status, 403);

    // Publishing without / with a wrong token is refused.
    let (status, _) = post_json(&server, "/packages/mathx/1.2.0", &publish_body(), None);
    assert_eq!(status, 401);
    let (status, _) = post_json(
        &server,
        "/packages/mathx/1.2.0",
        &publish_body(),
        Some("wrong"),
    );
    assert_eq!(status, 401);

    // Publish for real.
    let (status, body) = post_json(
        &server,
        "/packages/mathx/1.2.0",
        &publish_body(),
        Some("s3cret-token"),
    );
    assert_eq!(status, 201, "publish failed: {body}");
    assert!(body.contains(&sha256_hex(LIB.as_bytes())), "{body}");

    // Versions are immutable.
    let (status, body) = post_json(
        &server,
        "/packages/mathx/1.2.0",
        &publish_body(),
        Some("s3cret-token"),
    );
    assert_eq!(status, 409, "{body}");

    // Index + versions.
    let (status, body) = get(&server, "/packages");
    assert_eq!(status, 200);
    assert!(body.contains("\"mathx\""), "{body}");
    let (status, body) = get(&server, "/packages/mathx");
    assert_eq!(status, 200);
    assert!(body.contains("\"1.2.0\""), "{body}");
    let (status, _) = get(&server, "/packages/nope");
    assert_eq!(status, 404);

    // Metadata carries per-file SHA-256 of the published bytes.
    let (status, body) = get(&server, "/packages/mathx/1.2.0/yev-package.json");
    assert_eq!(status, 200, "{body}");
    assert!(body.contains(&sha256_hex(HELPER.as_bytes())), "{body}");
    assert!(body.contains("\"entry\":\"src/lib.yev\""), "{body}");

    // File download returns the exact bytes.
    let (status, body) = get(&server, "/packages/mathx/1.2.0/files/src/helper.yev");
    assert_eq!(status, 200);
    assert_eq!(body, HELPER);

    // Traversal, secrets and metadata sidecars are never served.
    for path in [
        "/packages/mathx/1.2.0/files/../yev-package.json",
        "/packages/mathx/1.2.0/files/%2e%2e/yev-package.json",
        "/packages/mathx/1.2.0/files/yev-files.json",
        "/packages/mathx/1.2.0/files/.env",
        "/packages/..%2f..%2fetc",
    ] {
        let (status, _) = get(&server, path);
        assert!(status == 400 || status == 404, "{path} returned {status}");
    }

    // Publishing a secret file is refused even with the token.
    let evil = format!(
        "{{\"entry\":\"src/lib.yev\",\"files\":[\
         {{\"path\":\"src/lib.yev\",\"content_base64\":\"{}\"}},\
         {{\"path\":\".env\",\"content_base64\":\"{}\"}}]}}",
        yev_studio::base64::encode(LIB.as_bytes()),
        yev_studio::base64::encode(b"SECRET=1")
    );
    let (status, body) = post_json(&server, "/packages/evil/0.1.0", &evil, Some("s3cret-token"));
    assert_eq!(status, 400, "{body}");
    assert!(!server.registry_dir.join("evil").exists());

    // Tampering with a published file on disk does not change the
    // hashes in the metadata (clients will reject the download).
    std::fs::write(
        server.registry_dir.join("mathx/1.2.0/src/helper.yev"),
        "fn triple(n: Int) -> Int { return 999; }\n",
    )
    .unwrap();
    let (status, body) = get(&server, "/packages/mathx/1.2.0/yev-package.json");
    assert_eq!(status, 200);
    assert!(
        body.contains(&sha256_hex(HELPER.as_bytes())),
        "metadata must keep publish-time hashes: {body}"
    );

    let _ = std::fs::remove_dir_all(&server.registry_dir);
}

#[test]
fn registry_serves_locally_published_package() {
    // A package laid down by `yevc publish` (no yev-files.json yet)
    // is served with computed hashes, and the sidecar is recorded.
    let server = start(None);
    let dir = server.registry_dir.join("legacy/0.1.0/src");
    std::fs::create_dir_all(&dir).unwrap();
    std::fs::write(dir.join("lib.yev"), LIB).unwrap();
    std::fs::write(dir.join("helper.yev"), HELPER).unwrap();
    std::fs::write(
        server.registry_dir.join("legacy/0.1.0/yev-package.json"),
        format!(
            "{{\"name\":\"legacy\",\"version\":\"0.1.0\",\"entry\":\"src/lib.yev\",\"entry-hash\":\"{}\"}}\n",
            yev_studio::hash::fnv_hash(LIB.as_bytes())
        ),
    )
    .unwrap();
    // A secret planted in the package must not be listed or served.
    std::fs::write(server.registry_dir.join("legacy/0.1.0/.env"), "SECRET=1").unwrap();

    let (status, body) = get(&server, "/packages/legacy/0.1.0/yev-package.json");
    assert_eq!(status, 200, "{body}");
    assert!(body.contains(&sha256_hex(LIB.as_bytes())), "{body}");
    assert!(!body.contains(".env"), "{body}");
    assert!(server
        .registry_dir
        .join("legacy/0.1.0/yev-files.json")
        .is_file());
    let (status, _) = get(&server, "/packages/legacy/0.1.0/files/.env");
    assert_eq!(status, 404);

    let _ = std::fs::remove_dir_all(&server.registry_dir);
}

#[test]
fn studio_ui_and_api_with_real_yevc() {
    if !yevc_path().is_file() {
        eprintln!(
            "skipping Studio API test: yevc not built at {}",
            yevc_path().display()
        );
        return;
    }
    let server = start(None);

    let (status, body) = get(&server, "/");
    assert_eq!(status, 200);
    assert!(body.contains("YEV Studio"), "UI missing title");
    assert!(body.contains("تشغيل"), "UI missing Arabic run button");

    let (status, body) = get(&server, "/api/health");
    assert_eq!(status, 200, "{body}");
    assert!(body.contains("\"ok\":true"), "{body}");

    // Run a real program.
    let source = "fn main() -> Int { println(6 * 7); return 0; }";
    let payload = format!("{{\"source\":{}}}", yev_studio::json::quoted(source));
    let (status, body) = post_json(&server, "/api/run", &payload, None);
    assert_eq!(status, 200, "{body}");
    assert!(body.contains("\"ok\":true"), "{body}");
    assert!(body.contains("42"), "{body}");

    // Check reports the real checker diagnostic for broken code.
    let broken = "fn main() -> Int { let x: Int = \"text\"; return x; }";
    let payload = format!("{{\"source\":{}}}", yev_studio::json::quoted(broken));
    let (status, body) = post_json(&server, "/api/check", &payload, None);
    assert_eq!(status, 200, "{body}");
    assert!(body.contains("\"ok\":false"), "{body}");
    assert!(
        body.contains("main.yev"),
        "diagnostic should name main.yev: {body}"
    );

    // Format returns formatted source.
    let messy = "fn main() -> Int {println(1);return 0;}";
    let payload = format!("{{\"source\":{}}}", yev_studio::json::quoted(messy));
    let (status, body) = post_json(&server, "/api/format", &payload, None);
    assert_eq!(status, 200, "{body}");
    assert!(body.contains("\"ok\":true"), "{body}");
    assert!(body.contains("println(1);"), "{body}");

    // A runaway program is killed at the timeout, not left running.
    let loop_src = "fn main() -> Int { loop { } return 0; }";
    let payload = format!("{{\"source\":{}}}", yev_studio::json::quoted(loop_src));
    let started = std::time::Instant::now();
    let (status, body) = post_json(&server, "/api/run", &payload, None);
    assert_eq!(status, 200, "{body}");
    assert!(body.contains("\"timed_out\":true"), "{body}");
    assert!(
        started.elapsed() < std::time::Duration::from_secs(20),
        "timeout took too long: {:?}",
        started.elapsed()
    );

    let _ = std::fs::remove_dir_all(&server.registry_dir);
}
