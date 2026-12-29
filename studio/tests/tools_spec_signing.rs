//! Signed-package registry behaviour over real HTTP: a valid
//! Ed25519 signature is verified at publish and served in metadata;
//! invalid or partial signatures are refused and nothing is stored.

use std::io::{Read, Write};
use std::net::TcpStream;
use std::path::PathBuf;
use yev_studio::hash::{fnv_hash, sha256_hex};
use yev_studio::sign::{sign_package, PackageFile};
use yev_studio::{App, Config};

struct Server {
    addr: std::net::SocketAddr,
    registry_dir: PathBuf,
}

fn temp_dir(tag: &str) -> PathBuf {
    let dir = std::env::temp_dir().join(format!(
        "yev-studio-signing-test-{tag}-{}-{}",
        std::process::id(),
        std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .unwrap()
            .as_nanos()
    ));
    std::fs::create_dir_all(&dir).unwrap();
    dir
}

fn start() -> Server {
    let registry_dir = temp_dir("registry");
    let listener = std::net::TcpListener::bind("127.0.0.1:0").unwrap();
    let addr = listener.local_addr().unwrap();
    let app = App::new(Config {
        registry_dir: Some(registry_dir.clone()),
        token: Some("tok".to_string()),
        allow_anonymous_publish: false,
        yevc: PathBuf::from("yevc"),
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

fn post(server: &Server, path: &str, body: &str) -> (u16, String) {
    request(
        server,
        &format!(
            "POST {path} HTTP/1.1\r\nHost: localhost\r\nContent-Type: application/json\r\n\
             Content-Length: {}\r\nAuthorization: Bearer tok\r\nConnection: close\r\n\r\n{body}",
            body.len()
        ),
    )
}

const LIB: &str = "fn quad(n: Int) -> Int { return n * 4; }\n";
const TOML: &str = "[package]\nname = \"mathx\"\nversion = \"1.0.0\"\nentry = \"src/lib.yev\"\n";

fn signed_body(seed: &[u8; 32], tamper_signature: bool) -> (String, String) {
    let files = vec![
        PackageFile {
            path: "src/lib.yev".into(),
            sha256: sha256_hex(LIB.as_bytes()),
            size: LIB.len() as u64,
        },
        PackageFile {
            path: "yev.toml".into(),
            sha256: sha256_hex(TOML.as_bytes()),
            size: TOML.len() as u64,
        },
    ];
    let (public_key, mut signature) = sign_package(
        seed,
        "mathx",
        "1.0.0",
        "src/lib.yev",
        &fnv_hash(LIB.as_bytes()),
        &files,
    );
    if tamper_signature {
        let last = signature.pop().unwrap();
        signature.push(if last == '0' { '1' } else { '0' });
    }
    let body = format!(
        "{{\"name\":\"mathx\",\"version\":\"1.0.0\",\"entry\":\"src/lib.yev\",\"files\":[\
         {{\"path\":\"src/lib.yev\",\"content_base64\":\"{}\"}},\
         {{\"path\":\"yev.toml\",\"content_base64\":\"{}\"}}],\
         \"signing-alg\":\"ed25519\",\"signing-public-key\":\"{public_key}\",\
         \"signature\":\"{signature}\"}}",
        yev_studio::base64::encode(LIB.as_bytes()),
        yev_studio::base64::encode(TOML.as_bytes()),
    );
    (body, public_key)
}

#[test]
fn signed_publish_verified_and_served_invalid_refused() {
    let server = start();
    let seed = [42u8; 32];

    // Invalid signature: refused, nothing stored.
    let (bad_body, _) = signed_body(&seed, true);
    let (status, body) = post(&server, "/packages/mathx/1.0.0", &bad_body);
    assert_eq!(status, 400, "{body}");
    assert!(body.contains("signature verification FAILED"), "{body}");
    assert!(!server.registry_dir.join("mathx/1.0.0").exists());

    // Partial signature: refused.
    let partial = format!(
        "{{\"name\":\"mathx\",\"version\":\"1.0.0\",\"entry\":\"src/lib.yev\",\"files\":[\
         {{\"path\":\"src/lib.yev\",\"content_base64\":\"{}\"}}],\
         \"signing-alg\":\"ed25519\"}}",
        yev_studio::base64::encode(LIB.as_bytes())
    );
    let (status, body) = post(&server, "/packages/mathx/1.0.0", &partial);
    assert_eq!(status, 400, "{body}");
    assert!(body.contains("partial signature"), "{body}");

    // Valid signature: published, served in metadata, stored on disk.
    let (good_body, public_key) = signed_body(&seed, false);
    let (status, body) = post(&server, "/packages/mathx/1.0.0", &good_body);
    assert_eq!(status, 201, "{body}");
    assert!(body.contains(&public_key), "{body}");

    let (status, meta) = get(&server, "/packages/mathx/1.0.0/yev-package.json");
    assert_eq!(status, 200, "{meta}");
    assert!(meta.contains("\"signing-alg\":\"ed25519\""), "{meta}");
    assert!(meta.contains(&public_key), "{meta}");
    assert!(meta.contains("\"signature\":\""), "{meta}");

    let stored =
        std::fs::read_to_string(server.registry_dir.join("mathx/1.0.0/yev-package.json")).unwrap();
    assert!(stored.contains(&public_key), "{stored}");
    assert!(stored.contains("\"files\""), "{stored}");

    // Tampering with the stored file does not change the signed
    // metadata the server serves (clients detect the mismatch).
    std::fs::write(
        server.registry_dir.join("mathx/1.0.0/src/lib.yev"),
        "fn quad(n: Int) -> Int { return 999; }\n",
    )
    .unwrap();
    let (status, meta2) = get(&server, "/packages/mathx/1.0.0/yev-package.json");
    assert_eq!(status, 200);
    assert_eq!(meta, meta2);
}
