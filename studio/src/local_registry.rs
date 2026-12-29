//! The Studio's local package registry, completed against the
//! compiler's own registry implementation (`src/tools.rs`):
//!
//! - Search/detail read the real on-disk registry layout
//!   (`<dir>/<name>/<version>/yev-package.json`, `.registry/`
//!   state) and, when a registry directory is configured, search
//!   itself runs through `yevc registry search` so the Studio
//!   shows exactly what the compiler resolves. The std units on
//!   disk are listed beside it, labelled `std` — they are not
//!   registry packages and are never presented as such.
//! - Publish / yank / unyank / audit delegate to the real
//!   `yevc publish`, `yevc yank|unyank` and
//!   `yevc registry audit` commands: immutability, hashing,
//!   signature and audit-chain rules stay the compiler's.
//! - TLS serving spawns the real `yevc registry serve` (TLS in
//!   YEV std/https.yev) on a loopback port with either
//!   operator-supplied cert/key files or a locally generated
//!   self-signed localhost certificate (openssl CLI). This is a
//!   local/self-hosted registry only: no public registry, domain
//!   or public-CA certificate is claimed, and clients must pin
//!   the local CA via `YEV_REGISTRY_CA_FILE`.

use crate::json::{self, Json};
use crate::registry::{valid_package_name, valid_version};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::time::{Duration, Instant};

#[derive(Clone, Debug)]
pub struct CatalogEntry {
    pub name: String,
    pub version: String,
    pub description: String,
    pub license: String,
    pub entry: String,
    /// "local-registry" | "std"
    pub source: String,
    pub yanked: bool,
    pub signed: bool,
    pub versions: Vec<String>,
    pub yanked_versions: Vec<String>,
    pub owners: Vec<String>,
    pub downloads: i64,
}

impl CatalogEntry {
    pub fn to_json(&self, installed: bool) -> Json {
        Json::obj(vec![
            ("name", Json::str(self.name.clone())),
            ("version", Json::str(self.version.clone())),
            ("description", Json::str(self.description.clone())),
            ("license", Json::str(self.license.clone())),
            ("entry", Json::str(self.entry.clone())),
            ("source", Json::str(self.source.clone())),
            ("yanked", Json::Bool(self.yanked)),
            ("signed", Json::Bool(self.signed)),
            ("installed", Json::Bool(installed)),
            (
                "versions",
                Json::Arr(self.versions.iter().cloned().map(Json::str).collect()),
            ),
            (
                "yanked_versions",
                Json::Arr(
                    self.yanked_versions
                        .iter()
                        .cloned()
                        .map(Json::str)
                        .collect(),
                ),
            ),
            (
                "owners",
                Json::Arr(self.owners.iter().cloned().map(Json::str).collect()),
            ),
            ("downloads", Json::num(self.downloads)),
        ])
    }
}

fn list_dirs(dir: &Path) -> Vec<String> {
    let mut names: Vec<String> = std::fs::read_dir(dir)
        .map(|entries| {
            entries
                .filter_map(|e| e.ok())
                .filter(|e| e.path().is_dir())
                .map(|e| e.file_name().to_string_lossy().to_string())
                .collect()
        })
        .unwrap_or_default();
    names.sort();
    names
}

fn version_key(v: &str) -> Vec<u64> {
    v.split(|c: char| !c.is_ascii_digit())
        .filter(|p| !p.is_empty())
        .map(|p| p.parse().unwrap_or(0))
        .collect()
}

fn sort_versions(versions: &mut [String]) {
    versions.sort_by(|a, b| version_key(a).cmp(&version_key(b)).then(a.cmp(b)));
}

/// Yanked (name, version) pairs from `.registry/yanked.json`.
/// The compiler owns the format; both the array-of-objects and
/// object shapes it has written are accepted on read.
pub fn yanked_pairs(registry_dir: &Path) -> Vec<(String, String)> {
    let path = registry_dir.join(".registry/yanked.json");
    let Ok(text) = std::fs::read_to_string(&path) else {
        return Vec::new();
    };
    let Ok(parsed) = json::parse(&text) else {
        return Vec::new();
    };
    let mut out = Vec::new();
    let mut collect = |items: &[Json]| {
        for item in items {
            match item {
                Json::Obj(_) => {
                    if let (Some(name), Some(version)) = (
                        item.get("name").and_then(Json::as_str),
                        item.get("version").and_then(Json::as_str),
                    ) {
                        out.push((name.to_string(), version.to_string()));
                    }
                }
                Json::Str(s) => {
                    if let Some((name, version)) = s.rsplit_once('@') {
                        out.push((name.to_string(), version.to_string()));
                    }
                }
                _ => {}
            }
        }
    };
    match &parsed {
        Json::Arr(items) => collect(items),
        Json::Obj(_) => {
            // Compiler format: {"yanked": {"name": ["1.0.0"]}}.
            if let Some(Json::Obj(packages)) = parsed.get("yanked") {
                for (name, versions) in packages {
                    if let Some(items) = versions.as_arr() {
                        for version in items.iter().filter_map(Json::as_str) {
                            out.push((name.clone(), version.to_string()));
                        }
                    }
                }
            } else if let Some(Json::Arr(items)) = parsed.get("yanked") {
                collect(items);
            }
        }
        _ => {}
    }
    out
}

fn toml_field(text: &str, key: &str) -> String {
    for line in text.lines() {
        let line = line.trim();
        if let Some((k, v)) = line.split_once('=') {
            if k.trim() == key {
                return v.trim().trim_matches('"').to_string();
            }
        }
    }
    String::new()
}

/// Scan the on-disk registry into catalog entries (one per
/// package, latest non-yanked version preferred).
pub fn scan_registry(registry_dir: &Path) -> Vec<CatalogEntry> {
    let yanked = yanked_pairs(registry_dir);
    let mut entries = Vec::new();
    for name in list_dirs(registry_dir) {
        if name.starts_with('.') || !valid_package_name(&name) {
            continue;
        }
        let mut versions: Vec<String> = list_dirs(&registry_dir.join(&name))
            .into_iter()
            .filter(|v| valid_version(v))
            .collect();
        sort_versions(&mut versions);
        if versions.is_empty() {
            continue;
        }
        let yanked_versions: Vec<String> = versions
            .iter()
            .filter(|v| yanked.iter().any(|(n, yv)| n == &name && yv == *v))
            .cloned()
            .collect();
        let latest = versions
            .iter()
            .rev()
            .find(|v| !yanked_versions.contains(v))
            .cloned()
            .unwrap_or_else(|| versions.last().cloned().unwrap_or_default());
        let dir = registry_dir.join(&name).join(&latest);
        let meta = std::fs::read_to_string(dir.join("yev-package.json"))
            .ok()
            .and_then(|t| json::parse(&t).ok());
        let manifest = std::fs::read_to_string(dir.join("yev.toml")).unwrap_or_default();
        let entry = meta
            .as_ref()
            .and_then(|m| m.get("entry"))
            .and_then(Json::as_str)
            .map(|s| s.to_string())
            .unwrap_or_else(|| toml_field(&manifest, "entry"));
        let signed = meta
            .as_ref()
            .map(|m| m.get("signature").is_some() || m.get("signing-public-key").is_some())
            .unwrap_or(false);
        entries.push(CatalogEntry {
            name: name.clone(),
            version: latest.clone(),
            description: toml_field(&manifest, "description"),
            license: toml_field(&manifest, "license"),
            entry,
            source: "local-registry".into(),
            yanked: yanked_versions.contains(&latest),
            signed,
            versions,
            yanked_versions,
            owners: Vec::new(),
            downloads: 0,
        });
    }
    entries
}

/// The std units on disk, labelled as std (not registry packages).
pub fn scan_std(std_dir: &Path) -> Vec<CatalogEntry> {
    let mut entries = Vec::new();
    if let Ok(read) = std::fs::read_dir(std_dir) {
        for entry in read.flatten() {
            let path = entry.path();
            if path.extension().and_then(|e| e.to_str()) != Some("yev") {
                continue;
            }
            let Some(stem) = path.file_stem().and_then(|n| n.to_str()) else {
                continue;
            };
            let desc = std::fs::read_to_string(&path)
                .unwrap_or_default()
                .lines()
                .find(|l| l.trim_start().starts_with("//"))
                .map(|l| l.trim_start().trim_start_matches('/').trim().to_string())
                .unwrap_or_default();
            entries.push(CatalogEntry {
                name: stem.to_string(),
                version: "std".into(),
                description: desc,
                license: String::new(),
                entry: format!("std/{stem}.yev"),
                source: "std".into(),
                yanked: false,
                signed: false,
                versions: vec!["std".into()],
                yanked_versions: Vec::new(),
                owners: Vec::new(),
                downloads: 0,
            });
        }
    }
    entries.sort_by(|a, b| a.name.cmp(&b.name));
    entries
}

pub struct CommandOutput {
    pub exit: Option<i32>,
    pub stdout: String,
    pub stderr: String,
}

pub fn run_yevc(yevc: &Path, args: &[&str], timeout: Duration) -> Result<CommandOutput, String> {
    let mut command = Command::new(yevc);
    command
        .args(args)
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());
    let mut child = command
        .spawn()
        .map_err(|e| format!("cannot start {}: {e}", yevc.display()))?;
    let deadline = Instant::now() + timeout;
    let status = loop {
        match child.try_wait() {
            Ok(Some(status)) => break Some(status),
            Ok(None) => {
                if Instant::now() >= deadline {
                    let _ = child.kill();
                    break child.wait().ok();
                }
                std::thread::sleep(Duration::from_millis(10));
            }
            Err(_) => break None,
        }
    };
    let output = child
        .wait_with_output()
        .map_err(|e| format!("cannot collect yevc output: {e}"))?;
    Ok(CommandOutput {
        exit: status.and_then(|s| s.code()).or_else(|| output.status.code()),
        stdout: String::from_utf8_lossy(&output.stdout).to_string(),
        stderr: String::from_utf8_lossy(&output.stderr).to_string(),
    })
}

/// Search through the compiler itself (`yevc registry search`),
/// merged with the disk scan (yanked/signed/versions) and the
/// std catalog. Returns (entries, note) where note says honestly
/// which sources answered.
pub fn search(
    yevc: &Path,
    registry_dir: Option<&Path>,
    std_dir: &Path,
    query: &str,
) -> (Vec<CatalogEntry>, String) {
    let q = query.to_lowercase();
    let matches = |e: &CatalogEntry| {
        q.is_empty()
            || e.name.to_lowercase().contains(&q)
            || e.description.to_lowercase().contains(&q)
    };
    let mut entries: Vec<CatalogEntry> = Vec::new();
    let note: String;
    if let Some(dir) = registry_dir {
        let scanned = scan_registry(dir);
        // The compiler's own search is authoritative for what
        // resolves (it hides yanked-only and blocked packages);
        // the scan enriches it and keeps yanked packages visible
        // as yanked instead of silently absent.
        let dir_text = dir.to_string_lossy().to_string();
        match run_yevc(
            yevc,
            &["registry", "search", &dir_text, query],
            Duration::from_secs(15),
        ) {
            Ok(out) if out.exit == Some(0) => {
                note = format!(
                    "local registry {} via yevc registry search + std catalog (no public registry)",
                    dir.display()
                );
                if let Ok(parsed) = json::parse(out.stdout.trim()) {
                    if let Some(Json::Arr(results)) = parsed.get("results") {
                        for result in results {
                            let Some(name) = result.get("name").and_then(Json::as_str) else {
                                continue;
                            };
                            let mut entry = scanned
                                .iter()
                                .find(|e| e.name == name)
                                .cloned()
                                .unwrap_or(CatalogEntry {
                                    name: name.to_string(),
                                    version: String::new(),
                                    description: String::new(),
                                    license: String::new(),
                                    entry: String::new(),
                                    source: "local-registry".into(),
                                    yanked: false,
                                    signed: false,
                                    versions: Vec::new(),
                                    yanked_versions: Vec::new(),
                                    owners: Vec::new(),
                                    downloads: 0,
                                });
                            if let Some(latest) = result.get("latest").and_then(Json::as_str) {
                                entry.version = latest.to_string();
                            }
                            if entry.description.is_empty() {
                                entry.description = result
                                    .get("description")
                                    .and_then(Json::as_str)
                                    .unwrap_or("")
                                    .to_string();
                            }
                            if entry.license.is_empty() {
                                entry.license = result
                                    .get("license")
                                    .and_then(Json::as_str)
                                    .unwrap_or("")
                                    .to_string();
                            }
                            entry.owners = result
                                .get("owners")
                                .and_then(Json::as_arr)
                                .map(|a| {
                                    a.iter()
                                        .filter_map(Json::as_str)
                                        .map(|s| s.to_string())
                                        .collect()
                                })
                                .unwrap_or_default();
                            entry.downloads =
                                result.get("downloads").and_then(Json::as_i64).unwrap_or(0);
                            entries.push(entry);
                        }
                    }
                }
                // Yanked-only / compiler-hidden packages stay
                // visible, marked, so yank is not a disappearance.
                for entry in scanned {
                    if !entries.iter().any(|e| e.name == entry.name) && matches(&entry) {
                        entries.push(entry);
                    }
                }
            }
            Ok(out) => {
                note = format!(
                    "yevc registry search failed (exit {:?}: {}); showing disk scan + std catalog (no public registry)",
                    out.exit,
                    out.stderr.trim()
                );
                entries.extend(scanned.into_iter().filter(|e| matches(e)));
            }
            Err(e) => {
                note = format!("{e}; showing disk scan + std catalog (no public registry)");
                entries.extend(scanned.into_iter().filter(|e| matches(e)));
            }
        }
    } else {
        note = "no local registry directory configured (--no-registry); std catalog only (no public registry)".into();
    }
    entries.extend(scan_std(std_dir).into_iter().filter(|e| matches(e)));
    entries.sort_by(|a, b| a.source.cmp(&b.source).then(a.name.cmp(&b.name)));
    (entries, note)
}

/// Publish the editor buffer as a library package through the
/// real `yevc publish` (checks the entry, hashes files, refuses
/// to replace an existing version).
pub fn publish_buffer(
    yevc: &Path,
    registry_dir: &Path,
    name: &str,
    version: &str,
    description: &str,
    license: &str,
    source: &str,
) -> Result<CommandOutput, String> {
    if !valid_package_name(name) {
        return Err(format!("invalid package name `{name}`"));
    }
    if !valid_version(version) {
        return Err(format!("invalid version `{version}`"));
    }
    std::fs::create_dir_all(registry_dir)
        .map_err(|e| format!("cannot create registry dir {}: {e}", registry_dir.display()))?;
    let project = std::env::temp_dir().join(format!(
        "yev-studio-publish-{}-{}",
        std::process::id(),
        std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .map(|d| d.as_nanos())
            .unwrap_or(0)
    ));
    let result = (|| {
        std::fs::create_dir_all(project.join("src"))
            .map_err(|e| format!("cannot create temp project: {e}"))?;
        let clean = |s: &str| s.replace(['"', '\n', '\r'], " ");
        let manifest = format!(
            "[package]\nname = \"{}\"\nversion = \"{}\"\nentry = \"src/lib.yev\"\ndescription = \"{}\"\nlicense = \"{}\"\n",
            clean(name),
            clean(version),
            clean(description),
            clean(license)
        );
        std::fs::write(project.join("yev.toml"), manifest)
            .map_err(|e| format!("cannot write yev.toml: {e}"))?;
        std::fs::write(project.join("src/lib.yev"), source)
            .map_err(|e| format!("cannot write src/lib.yev: {e}"))?;
        run_yevc(
            yevc,
            &[
                "publish",
                &project.to_string_lossy(),
                &registry_dir.to_string_lossy(),
            ],
            Duration::from_secs(30),
        )
    })();
    let _ = std::fs::remove_dir_all(&project);
    result
}

/// A running `yevc registry serve` TLS child (loopback only).
pub struct TlsRegistry {
    child: Child,
    pub port: u16,
    pub cert_path: PathBuf,
    pub key_path: PathBuf,
    pub ca_path: PathBuf,
    pub self_signed: bool,
    pub log_path: PathBuf,
}

impl TlsRegistry {
    pub fn alive(&mut self) -> bool {
        matches!(self.child.try_wait(), Ok(None))
    }

    pub fn url(&self) -> String {
        format!("https://127.0.0.1:{}", self.port)
    }

    pub fn stop(&mut self) {
        let _ = self.child.kill();
        let _ = self.child.wait();
    }

    pub fn log_tail(&self) -> String {
        let text = std::fs::read_to_string(&self.log_path).unwrap_or_default();
        let lines: Vec<&str> = text.lines().collect();
        lines[lines.len().saturating_sub(8)..].join("\n")
    }

    pub fn status_json(&mut self) -> Json {
        let running = self.alive();
        let cert_pem = std::fs::read_to_string(&self.ca_path).unwrap_or_default();
        Json::obj(vec![
            ("running", Json::Bool(running)),
            ("url", Json::str(self.url())),
            ("port", Json::num(self.port as i64)),
            ("self_signed", Json::Bool(self.self_signed)),
            ("cert_path", Json::str(self.cert_path.to_string_lossy().to_string())),
            ("ca_file", Json::str(self.ca_path.to_string_lossy().to_string())),
            ("cert_pem", Json::str(cert_pem)),
            (
                "client_env",
                Json::str(format!(
                    "YEV_REGISTRY={} YEV_REGISTRY_CA_FILE={}",
                    self.url(),
                    self.ca_path.display()
                )),
            ),
            (
                "note",
                Json::str(
                    "local/self-hosted TLS registry on loopback; not a public registry. \
                     Clients must pin this CA file (no skip-verify).",
                ),
            ),
            ("log_tail", Json::str(self.log_tail())),
        ])
    }
}

impl Drop for TlsRegistry {
    fn drop(&mut self) {
        self.stop();
    }
}

fn free_port() -> Result<u16, String> {
    let listener = std::net::TcpListener::bind("127.0.0.1:0")
        .map_err(|e| format!("cannot pick a free loopback port: {e}"))?;
    listener
        .local_addr()
        .map(|a| a.port())
        .map_err(|e| format!("cannot read free port: {e}"))
}

/// Generate a local CA + localhost leaf certificate with the
/// openssl CLI into `<registry>/.registry/studio-tls/`. A bare
/// self-signed leaf is rejected by the compiler's own TLS
/// client ("leaf certificate is a CA certificate"), so the
/// honest local setup is a private CA (pinned by clients via
/// YEV_REGISTRY_CA_FILE) signing a leaf for localhost /
/// 127.0.0.1. Honest failure when openssl is absent: the
/// operator can pass cert/key file paths instead. Private keys
/// never leave that directory and are never returned over the
/// API; the CA certificate is public and is returned.
/// Returns (leaf chain, leaf key, CA certificate).
fn generate_local_ca(registry_dir: &Path) -> Result<(PathBuf, PathBuf, PathBuf), String> {
    let dir = registry_dir.join(".registry/studio-tls");
    std::fs::create_dir_all(&dir)
        .map_err(|e| format!("cannot create {}: {e}", dir.display()))?;
    let ca = dir.join("ca.pem");
    let ca_key = dir.join("ca-key.pem");
    let cert = dir.join("cert.pem");
    let key = dir.join("key.pem");
    if ca.is_file() && cert.is_file() && key.is_file() {
        return Ok((cert, key, ca));
    }
    let run = |args: Vec<String>| -> Result<(), String> {
        let output = Command::new("openssl")
            .args(&args)
            .stdin(Stdio::null())
            .output()
            .map_err(|e| {
                format!(
                    "cannot run openssl to generate a local CA/leaf certificate ({e}); \
                     pass cert/key file paths instead"
                )
            })?;
        if output.status.success() {
            Ok(())
        } else {
            Err(format!(
                "openssl certificate generation failed: {}",
                String::from_utf8_lossy(&output.stderr).trim()
            ))
        }
    };
    let text = |path: &Path| path.to_string_lossy().to_string();
    // 1. Local CA (self-signed, CA:TRUE).
    run(vec![
        "req".into(), "-x509".into(), "-newkey".into(), "rsa:2048".into(),
        "-nodes".into(), "-keyout".into(), text(&ca_key),
        "-out".into(), text(&ca), "-days".into(), "365".into(),
        "-subj".into(), "/CN=YEV Studio local registry CA".into(),
        "-addext".into(), "basicConstraints=critical,CA:TRUE".into(),
        "-addext".into(), "keyUsage=critical,keyCertSign,cRLSign".into(),
    ])?;
    // 2. Leaf key + CSR for localhost / 127.0.0.1.
    let csr = dir.join("leaf.csr");
    run(vec![
        "req".into(), "-newkey".into(), "rsa:2048".into(), "-nodes".into(),
        "-keyout".into(), text(&key), "-out".into(), text(&csr),
        "-subj".into(), "/CN=localhost".into(),
    ])?;
    // 3. Sign the leaf with the local CA (not a CA itself).
    let leaf = dir.join("leaf.pem");
    let ext = dir.join("leaf.ext");
    std::fs::write(
        &ext,
        "basicConstraints=critical,CA:FALSE\n\
         keyUsage=critical,digitalSignature,keyEncipherment\n\
         extendedKeyUsage=serverAuth\n\
         subjectAltName=DNS:localhost,IP:127.0.0.1\n",
    )
    .map_err(|e| format!("cannot write leaf extensions: {e}"))?;
    run(vec![
        "x509".into(), "-req".into(), "-in".into(), text(&csr),
        "-CA".into(), text(&ca), "-CAkey".into(), text(&ca_key),
        "-CAcreateserial".into(), "-out".into(), text(&leaf),
        "-days".into(), "365".into(), "-extfile".into(), text(&ext),
    ])?;
    // 4. Chain file for the server: leaf + CA.
    let chain = format!(
        "{}{}",
        std::fs::read_to_string(&leaf).map_err(|e| format!("cannot read leaf cert: {e}"))?,
        std::fs::read_to_string(&ca).map_err(|e| format!("cannot read CA cert: {e}"))?
    );
    std::fs::write(&cert, chain).map_err(|e| format!("cannot write cert chain: {e}"))?;
    let _ = std::fs::remove_file(&csr);
    let _ = std::fs::remove_file(&ext);
    #[cfg(unix)]
    {
        use std::os::unix::fs::PermissionsExt;
        for secret in [&key, &ca_key] {
            let _ = std::fs::set_permissions(secret, std::fs::Permissions::from_mode(0o600));
        }
    }
    Ok((cert, key, ca))
}

/// Start `yevc registry serve <dir> --port <n> --cert <f>
/// --key <f>` on loopback and wait until it accepts connections
/// (or exits, reporting its log). `cert`/`key` of None means
/// generate/reuse the local self-signed localhost pair.
pub fn start_tls(
    yevc: &Path,
    registry_dir: &Path,
    port: Option<u16>,
    cert: Option<&Path>,
    key: Option<&Path>,
) -> Result<TlsRegistry, String> {
    std::fs::create_dir_all(registry_dir)
        .map_err(|e| format!("cannot create registry dir {}: {e}", registry_dir.display()))?;
    let (cert_path, key_path, ca_path, self_signed) = match (cert, key) {
        (Some(cert), Some(key)) => {
            if !cert.is_file() {
                return Err(format!("certificate file {} does not exist", cert.display()));
            }
            if !key.is_file() {
                return Err(format!("key file {} does not exist", key.display()));
            }
            (cert.to_path_buf(), key.to_path_buf(), cert.to_path_buf(), false)
        }
        (None, None) => {
            let (cert, key, ca) = generate_local_ca(registry_dir)?;
            (cert, key, ca, true)
        }
        _ => return Err("pass both cert and key paths, or neither (self-signed local)".into()),
    };
    let port = match port {
        Some(0) | None => free_port()?,
        Some(p) => p,
    };
    let log_path = registry_dir.join(".registry/studio-tls/serve.log");
    if let Some(parent) = log_path.parent() {
        let _ = std::fs::create_dir_all(parent);
    }
    let log = std::fs::File::create(&log_path)
        .map_err(|e| format!("cannot create TLS registry log: {e}"))?;
    let log_err = log
        .try_clone()
        .map_err(|e| format!("cannot clone TLS registry log: {e}"))?;
    let mut command = Command::new(yevc);
    command
        .arg("registry")
        .arg("serve")
        .arg(registry_dir)
        .arg("--port")
        .arg(port.to_string())
        .arg("--cert")
        .arg(&cert_path)
        .arg("--key")
        .arg(&key_path)
        .stdin(Stdio::null())
        .stdout(Stdio::from(log))
        .stderr(Stdio::from(log_err));
    let child = command
        .spawn()
        .map_err(|e| format!("cannot start yevc registry serve: {e}"))?;
    let mut tls = TlsRegistry {
        child,
        port,
        cert_path,
        key_path,
        ca_path,
        self_signed,
        log_path,
    };
    // The serve helper is a YEV program built on first use; give
    // it time, but report its own log if it exits.
    let deadline = Instant::now() + Duration::from_secs(60);
    loop {
        if !tls.alive() {
            return Err(format!(
                "yevc registry serve exited during startup:\n{}",
                tls.log_tail()
            ));
        }
        // Readiness from the helper's own log line, never a
        // plain-TCP probe: a bare connect/close is not a TLS
        // ClientHello and must not be how we health-check a
        // TLS server.
        if tls.log_tail().contains("serving https://") {
            std::thread::sleep(Duration::from_millis(500));
            if tls.alive() {
                return Ok(tls);
            }
            return Err(format!(
                "yevc registry serve exited during startup:\n{}",
                tls.log_tail()
            ));
        }
        if Instant::now() >= deadline {
            let tail = tls.log_tail();
            tls.stop();
            return Err(format!(
                "yevc registry serve did not accept connections on 127.0.0.1:{port} in time:\n{tail}"
            ));
        }
        std::thread::sleep(Duration::from_millis(150));
    }
}

