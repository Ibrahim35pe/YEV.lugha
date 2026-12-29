//! HTTP package registry: serves and accepts packages in exactly the
//! on-disk layout `yevc publish`/`yevc add` use locally
//! (`<registry>/<name>/<version>/...` + `yev-package.json`), so a
//! directory can be used both ways.
//!
//! Integrity: at publish time the server records every file's
//! SHA-256 in a sidecar `yev-files.json` and serves that list in the
//! metadata; clients verify each download against it (and the entry
//! against the publish-time FNV `entry-hash`). Publishers may sign
//! the package with Ed25519 (`yev-studio publish --sign-key`, or
//! `yevc publish --sign-key` for a local registry): the server
//! verifies the signature over name/version/entry/file hashes at
//! publish time and serves it in the metadata, and clients verify
//! it again before caching, with an optional trust policy
//! (YEV_REQUIRE_SIGNATURE / YEV_TRUSTED_PUBLIC_KEYS). For unsigned
//! packages published locally with `yevc publish` (no sidecar yet),
//! the sidecar is created on first serve — trust-on-first-use:
//! tampering before that first serve cannot be detected, tampering
//! after it can. Without a client trust policy a malicious server
//! can still serve a self-consistent unsigned/self-signed package.

use crate::hash::{fnv_hash, sha256_hex, token_eq};
use crate::http::{Request, Response};
use crate::json::{self, Json};
use std::path::{Path, PathBuf};

pub const MAX_FILES: usize = 512;
pub const MAX_FILE_BYTES: usize = 8 * 1024 * 1024;
pub const MAX_PACKAGE_BYTES: usize = 32 * 1024 * 1024;

/// Same rules as yevc (src/tools.rs).
pub fn valid_package_name(name: &str) -> bool {
    !name.is_empty()
        && name.len() <= 64
        && !name.starts_with(['.', '-'])
        && name
            .chars()
            .all(|c| c.is_ascii_alphanumeric() || c == '-' || c == '_')
}

pub fn valid_version(version: &str) -> bool {
    !version.is_empty()
        && version.len() <= 64
        && !version.contains("..")
        && !version.starts_with('.')
        && version
            .chars()
            .all(|c| c.is_ascii_alphanumeric() || matches!(c, '.' | '-' | '_' | '+'))
}

/// A package-relative path that cannot escape the package directory.
pub fn safe_package_path(path: &str) -> bool {
    !path.is_empty()
        && path.len() <= 512
        && !path.starts_with('/')
        && !path.contains('\\')
        && !path.chars().any(|c| c.is_control())
        && path.split('/').count() <= 32
        && path
            .split('/')
            .all(|seg| !seg.is_empty() && seg != "." && seg != "..")
}

/// Files that must never be published or served, mirroring
/// `yevc publish`'s copy rules.
pub fn is_secret_path(path: &str) -> bool {
    path.split('/').any(|seg| {
        seg == ".git"
            || seg == ".env"
            || seg.starts_with(".env.")
            || seg.ends_with(".keystore")
            || seg.ends_with(".yevkey")
            || seg.ends_with(".yevkey.pub")
            || seg == "yev-package.json"
            || seg == "yev-files.json"
    })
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

pub struct Registry {
    pub dir: PathBuf,
    pub token: Option<String>,
    pub allow_anonymous_publish: bool,
}

struct FileInfo {
    path: String,
    sha256: String,
    size: u64,
}

struct MetaInfo {
    entry: String,
    entry_hash: String,
    files: Option<Vec<FileInfo>>,
    /// (alg, public key hex, signature hex)
    signature: Option<(String, String, String)>,
}

fn signature_json(signature: &Option<(String, String, String)>) -> String {
    match signature {
        Some((alg, public_key, sig)) => format!(
            ",\"signing-alg\":{},\"signing-public-key\":{},\"signature\":{}",
            json::quoted(alg),
            json::quoted(public_key),
            json::quoted(sig)
        ),
        None => String::new(),
    }
}

fn files_json(files: &[FileInfo]) -> String {
    let items: Vec<String> = files
        .iter()
        .map(|f| {
            format!(
                "{{\"path\":{},\"sha256\":{},\"size\":{}}}",
                json::quoted(&f.path),
                json::quoted(&f.sha256),
                f.size
            )
        })
        .collect();
    format!("[{}]", items.join(","))
}

/// Walk a published package directory collecting publishable files
/// (no secrets, no metadata sidecars, no symlinks).
fn collect_package_files(dir: &Path) -> Result<Vec<FileInfo>, String> {
    fn walk(base: &Path, dir: &Path, out: &mut Vec<FileInfo>) -> Result<(), String> {
        let mut entries: Vec<_> = std::fs::read_dir(dir)
            .map_err(|e| format!("cannot read {}: {e}", dir.display()))?
            .collect::<Result<_, _>>()
            .map_err(|e| format!("cannot read {}: {e}", dir.display()))?;
        entries.sort_by_key(|e| e.file_name());
        for entry in entries {
            let path = entry.path();
            let file_type = entry
                .file_type()
                .map_err(|e| format!("cannot stat {}: {e}", path.display()))?;
            if file_type.is_symlink() {
                continue;
            }
            let rel = path
                .strip_prefix(base)
                .unwrap()
                .to_string_lossy()
                .replace('\\', "/");
            if file_type.is_dir() {
                if matches!(rel.rsplit('/').next(), Some(".git" | "build" | "target")) {
                    continue;
                }
                walk(base, &path, out)?;
            } else if file_type.is_file() && !is_secret_path(&rel) {
                let bytes = std::fs::read(&path)
                    .map_err(|e| format!("cannot read {}: {e}", path.display()))?;
                out.push(FileInfo {
                    path: rel,
                    sha256: sha256_hex(&bytes),
                    size: bytes.len() as u64,
                });
            }
        }
        Ok(())
    }
    let mut files = Vec::new();
    walk(dir, dir, &mut files)?;
    files.sort_by(|a, b| a.path.cmp(&b.path));
    Ok(files)
}

impl Registry {
    fn package_dir(&self, name: &str, version: &str) -> PathBuf {
        self.dir.join(name).join(version)
    }

    /// Route a /packages... request. `segments` are decoded path
    /// segments starting with "packages".
    pub fn handle(&self, request: &Request, segments: &[String]) -> Response {
        match (request.method.as_str(), segments.len()) {
            ("GET" | "HEAD", 1) => self.list_packages(),
            ("GET" | "HEAD", 2) => self.list_versions(&segments[1]),
            ("GET" | "HEAD", 4) if segments[3] == "yev-package.json" => {
                self.metadata(&segments[1], &segments[2])
            }
            ("GET" | "HEAD", n) if n >= 5 && segments[3] == "files" => {
                self.serve_file(&segments[1], &segments[2], &segments[4..].join("/"))
            }
            ("POST", 3) => self.publish(request, &segments[1], &segments[2]),
            _ => Response::error(
                404,
                "unknown registry route (GET /packages, GET /packages/{name}, \
                 GET /packages/{name}/{version}/yev-package.json, \
                 GET /packages/{name}/{version}/files/{path}, \
                 POST /packages/{name}/{version})",
            ),
        }
    }

    fn list_packages(&self) -> Response {
        let names: Vec<String> = list_dirs(&self.dir)
            .into_iter()
            .filter(|n| valid_package_name(n))
            .collect();
        let items: Vec<String> = names.iter().map(|n| json::quoted(n)).collect();
        Response::json(200, format!("{{\"packages\":[{}]}}\n", items.join(",")))
    }

    fn list_versions(&self, name: &str) -> Response {
        if !valid_package_name(name) {
            return Response::error(400, &format!("invalid package name `{name}`"));
        }
        let mut versions: Vec<String> = list_dirs(&self.dir.join(name))
            .into_iter()
            .filter(|v| valid_version(v))
            .collect();
        if versions.is_empty() {
            return Response::error(404, &format!("package `{name}` not found"));
        }
        sort_versions(&mut versions);
        let items: Vec<String> = versions.iter().map(|v| json::quoted(v)).collect();
        Response::json(
            200,
            format!(
                "{{\"name\":{},\"versions\":[{}]}}\n",
                json::quoted(name),
                items.join(",")
            ),
        )
    }

    /// Entry, entry-hash, file list and signature from
    /// yev-package.json, or synthesized for a legacy package
    /// directory without metadata.
    fn entry_info(&self, dir: &Path, name: &str, version: &str) -> Result<MetaInfo, Response> {
        let meta_path = dir.join("yev-package.json");
        if meta_path.is_file() {
            let text = std::fs::read_to_string(&meta_path)
                .map_err(|e| Response::error(500, &format!("cannot read metadata: {e}")))?;
            let parsed = json::parse(&text)
                .map_err(|e| Response::error(500, &format!("corrupt yev-package.json: {e}")))?;
            let get = |key: &str| parsed.get(key).and_then(Json::as_str).map(str::to_string);
            if let Some(meta_name) = get("name") {
                if meta_name != name {
                    return Err(Response::error(
                        500,
                        &format!("metadata name `{meta_name}` does not match `{name}`"),
                    ));
                }
            }
            if let Some(meta_version) = get("version") {
                if meta_version != version {
                    return Err(Response::error(
                        500,
                        &format!("metadata version `{meta_version}` does not match `{version}`"),
                    ));
                }
            }
            let entry = get("entry")
                .ok_or_else(|| Response::error(500, "yev-package.json has no \"entry\" field"))?;
            let entry_hash = match get("entry-hash") {
                Some(h) => h,
                None => {
                    let bytes = std::fs::read(dir.join(&entry)).map_err(|e| {
                        Response::error(500, &format!("cannot read entry `{entry}`: {e}"))
                    })?;
                    fnv_hash(&bytes)
                }
            };
            // A file list recorded in the metadata itself (signed
            // packages carry one) is authoritative over the sidecar.
            let files = parsed
                .get("files")
                .and_then(Json::as_arr)
                .and_then(|items| {
                    let mut files = Vec::new();
                    for item in items {
                        let (Some(path), Some(sha), Some(size)) = (
                            item.get("path").and_then(Json::as_str),
                            item.get("sha256").and_then(Json::as_str),
                            item.get("size").and_then(|n| match n {
                                Json::Num(v) if *v >= 0.0 => Some(*v as u64),
                                _ => None,
                            }),
                        ) else {
                            return None;
                        };
                        files.push(FileInfo {
                            path: path.to_string(),
                            sha256: sha.to_string(),
                            size,
                        });
                    }
                    if files.is_empty() {
                        None
                    } else {
                        Some(files)
                    }
                });
            let signature = match (
                get("signing-alg"),
                get("signing-public-key"),
                get("signature"),
            ) {
                (None, None, None) => None,
                (Some(alg), Some(public_key), Some(sig)) => Some((alg, public_key, sig)),
                _ => {
                    return Err(Response::error(
                        500,
                        "yev-package.json has a partial signature; refusing to serve it",
                    ))
                }
            };
            Ok(MetaInfo {
                entry,
                entry_hash,
                files,
                signature,
            })
        } else {
            for candidate in ["src/lib.yev", "lib.yev", "src/main.yev"] {
                if dir.join(candidate).is_file() {
                    let bytes = std::fs::read(dir.join(candidate))
                        .map_err(|e| Response::error(500, &format!("cannot read entry: {e}")))?;
                    return Ok(MetaInfo {
                        entry: candidate.to_string(),
                        entry_hash: fnv_hash(&bytes),
                        files: None,
                        signature: None,
                    });
                }
            }
            Err(Response::error(
                404,
                &format!(
                    "package `{name}` {version} has no yev-package.json and no conventional entry"
                ),
            ))
        }
    }

    /// The publish-time file list. Reads the sidecar when present
    /// (so post-publish tampering is detectable by clients);
    /// otherwise computes it from disk and records it (TOFU).
    fn file_list(&self, dir: &Path) -> Result<Vec<FileInfo>, Response> {
        let sidecar = dir.join("yev-files.json");
        if sidecar.is_file() {
            if let Ok(text) = std::fs::read_to_string(&sidecar) {
                if let Ok(parsed) = json::parse(&text) {
                    if let Some(items) = parsed.get("files").and_then(Json::as_arr) {
                        let mut files = Vec::new();
                        let mut ok = true;
                        for item in items {
                            let (Some(path), Some(sha), Some(size)) = (
                                item.get("path").and_then(Json::as_str),
                                item.get("sha256").and_then(Json::as_str),
                                item.get("size").and_then(|n| match n {
                                    Json::Num(v) if *v >= 0.0 => Some(*v as u64),
                                    _ => None,
                                }),
                            ) else {
                                ok = false;
                                break;
                            };
                            files.push(FileInfo {
                                path: path.to_string(),
                                sha256: sha.to_string(),
                                size,
                            });
                        }
                        if ok && !files.is_empty() {
                            return Ok(files);
                        }
                    }
                }
            }
            // A corrupt sidecar is a server-side integrity problem;
            // do not silently recompute hashes over tampered files.
            return Err(Response::error(
                500,
                "yev-files.json in this package is corrupt; refusing to serve unverifiable hashes",
            ));
        }
        let files = collect_package_files(dir).map_err(|e| Response::error(500, &e))?;
        // Record for future serves; a read-only registry still serves.
        let tmp = dir.join(format!(".yev-files-{}.tmp", std::process::id()));
        if std::fs::write(&tmp, format!("{{\"files\":{}}}\n", files_json(&files))).is_ok() {
            let _ = std::fs::rename(&tmp, &sidecar);
        }
        Ok(files)
    }

    fn metadata(&self, name: &str, version: &str) -> Response {
        if !valid_package_name(name) || !valid_version(version) {
            return Response::error(400, "invalid package name or version");
        }
        let dir = self.package_dir(name, version);
        if !dir.is_dir() {
            return Response::error(404, &format!("package `{name}` {version} not found"));
        }
        let meta = match self.entry_info(&dir, name, version) {
            Ok(v) => v,
            Err(r) => return r,
        };
        let files = match meta.files {
            Some(files) => files,
            None => match self.file_list(&dir) {
                Ok(f) => f,
                Err(r) => return r,
            },
        };
        Response::json(
            200,
            format!(
                "{{\"name\":{},\"version\":{},\"entry\":{},\"entry-hash\":{},\"files\":{}{}}}\n",
                json::quoted(name),
                json::quoted(version),
                json::quoted(&meta.entry),
                json::quoted(&meta.entry_hash),
                files_json(&files),
                signature_json(&meta.signature)
            ),
        )
    }

    fn serve_file(&self, name: &str, version: &str, rel: &str) -> Response {
        if !valid_package_name(name) || !valid_version(version) {
            return Response::error(400, "invalid package name or version");
        }
        if !safe_package_path(rel) || is_secret_path(rel) {
            return Response::error(404, &format!("file `{rel}` not found"));
        }
        let dir = self.package_dir(name, version);
        let path = dir.join(rel);
        // The canonical path must stay inside the package directory
        // (defeats symlinks planted in the registry).
        let (Ok(canon_dir), Ok(canon_path)) = (dir.canonicalize(), path.canonicalize()) else {
            return Response::error(404, &format!("file `{rel}` not found"));
        };
        if !canon_path.starts_with(&canon_dir) || !canon_path.is_file() {
            return Response::error(404, &format!("file `{rel}` not found"));
        }
        match std::fs::read(&canon_path) {
            Ok(bytes) => {
                let content_type = if rel.ends_with(".yev")
                    || rel.ends_with(".toml")
                    || rel.ends_with(".md")
                    || rel.ends_with(".txt")
                    || rel.ends_with(".json")
                {
                    "text/plain; charset=utf-8"
                } else {
                    "application/octet-stream"
                };
                Response::text(200, content_type, bytes)
            }
            Err(e) => Response::error(500, &format!("cannot read file `{rel}`: {e}")),
        }
    }

    fn publish_authorized(&self, request: &Request) -> bool {
        if let Some(expected) = &self.token {
            return request
                .header("authorization")
                .and_then(|h| h.strip_prefix("Bearer "))
                .is_some_and(|given| token_eq(given.trim(), expected));
        }
        // No token configured: loopback publishers only, unless the
        // operator explicitly allowed anonymous publishing.
        self.allow_anonymous_publish || request.peer.ip().is_loopback()
    }

    fn publish(&self, request: &Request, name: &str, version: &str) -> Response {
        if !self.publish_authorized(request) {
            return Response::error(
                401,
                "publishing requires a bearer token (Authorization: Bearer <token>)",
            );
        }
        if !valid_package_name(name) {
            return Response::error(400, &format!("invalid package name `{name}`"));
        }
        if !valid_version(version) {
            return Response::error(400, &format!("invalid version `{version}`"));
        }
        let body = match std::str::from_utf8(&request.body) {
            Ok(b) => b,
            Err(_) => return Response::error(400, "publish body is not UTF-8 JSON"),
        };
        let parsed = match json::parse(body) {
            Ok(p) => p,
            Err(e) => return Response::error(400, &format!("invalid publish JSON: {e}")),
        };
        // The URL is authoritative; a contradicting body is a client bug.
        for (key, expected) in [("name", name), ("version", version)] {
            if let Some(given) = parsed.get(key).and_then(Json::as_str) {
                if given != expected {
                    return Response::error(
                        400,
                        &format!("publish body {key} `{given}` does not match URL `{expected}`"),
                    );
                }
            }
        }
        let Some(entry) = parsed.get("entry").and_then(Json::as_str) else {
            return Response::error(400, "publish body has no \"entry\" string");
        };
        if !safe_package_path(entry) || is_secret_path(entry) {
            return Response::error(400, &format!("unsafe entry path `{entry}`"));
        }
        let Some(files_list) = parsed.get("files").and_then(Json::as_arr) else {
            return Response::error(400, "publish body has no \"files\" list");
        };
        if files_list.is_empty() || files_list.len() > MAX_FILES {
            return Response::error(400, &format!("publish must contain 1..={MAX_FILES} files"));
        }
        let mut files: Vec<(String, Vec<u8>)> = Vec::new();
        let mut total: usize = 0;
        for item in files_list {
            let (Some(path), Some(content)) = (
                item.get("path").and_then(Json::as_str),
                item.get("content_base64").and_then(Json::as_str),
            ) else {
                return Response::error(
                    400,
                    "each published file needs \"path\" and \"content_base64\"",
                );
            };
            if !safe_package_path(path) {
                return Response::error(400, &format!("unsafe file path `{path}`"));
            }
            if is_secret_path(path) {
                return Response::error(
                    400,
                    &format!("refusing to publish `{path}` (secret or registry metadata)"),
                );
            }
            if files.iter().any(|(seen, _)| seen == path) {
                return Response::error(400, &format!("file `{path}` listed twice"));
            }
            let bytes = match crate::base64::decode(content) {
                Ok(b) => b,
                Err(e) => {
                    return Response::error(400, &format!("file `{path}`: {e}"));
                }
            };
            if bytes.len() > MAX_FILE_BYTES {
                return Response::error(
                    413,
                    &format!(
                        "file `{path}` is over the {} MiB limit",
                        MAX_FILE_BYTES / (1024 * 1024)
                    ),
                );
            }
            total += bytes.len();
            if total > MAX_PACKAGE_BYTES {
                return Response::error(
                    413,
                    &format!(
                        "package is over the {} MiB limit",
                        MAX_PACKAGE_BYTES / (1024 * 1024)
                    ),
                );
            }
            files.push((path.to_string(), bytes));
        }
        let Some((_, entry_bytes)) = files.iter().find(|(p, _)| p == entry) else {
            return Response::error(400, &format!("entry `{entry}` is not among the files"));
        };
        let entry_hash = fnv_hash(entry_bytes);
        // Optional Ed25519 signature over the package identity and
        // file hashes. A partial or invalid signature is refused:
        // the registry never stores a package whose signature does
        // not verify, so clients can trust what metadata serves.
        let sig_field = |key: &str| parsed.get(key).and_then(Json::as_str).map(str::to_string);
        let signature = match (
            sig_field("signing-alg"),
            sig_field("signing-public-key"),
            sig_field("signature"),
        ) {
            (None, None, None) => None,
            (Some(alg), Some(public_key), Some(sig)) => {
                if alg != "ed25519" {
                    return Response::error(400, &format!("unsupported signing algorithm `{alg}`"));
                }
                let package_files: Vec<crate::sign::PackageFile> = files
                    .iter()
                    .map(|(path, bytes)| crate::sign::PackageFile {
                        path: path.clone(),
                        sha256: sha256_hex(bytes),
                        size: bytes.len() as u64,
                    })
                    .collect();
                if let Err(e) = crate::sign::verify_package_signature(
                    name,
                    version,
                    entry,
                    &entry_hash,
                    &package_files,
                    &public_key,
                    &sig,
                ) {
                    return Response::error(400, &e);
                }
                Some((
                    alg,
                    public_key.to_ascii_lowercase(),
                    sig.to_ascii_lowercase(),
                ))
            }
            _ => return Response::error(
                400,
                "partial signature: need signing-alg, signing-public-key and signature together",
            ),
        };
        let dest = self.package_dir(name, version);
        if dest.exists() {
            return Response::error(
                409,
                &format!("{name} {version} is already published; versions are immutable"),
            );
        }
        // Stage beside the destination, then rename: a failed publish
        // leaves no half-written version behind.
        let name_dir = self.dir.join(name);
        if let Err(e) = std::fs::create_dir_all(&name_dir) {
            return Response::error(500, &format!("cannot create registry directory: {e}"));
        }
        let staging = name_dir.join(format!(".staging-{version}-{}", std::process::id()));
        let write_all = (|| -> Result<Vec<FileInfo>, String> {
            if staging.exists() {
                std::fs::remove_dir_all(&staging)
                    .map_err(|e| format!("cannot clear staging: {e}"))?;
            }
            std::fs::create_dir_all(&staging).map_err(|e| format!("cannot create staging: {e}"))?;
            let mut infos = Vec::new();
            for (path, bytes) in &files {
                let target = staging.join(path);
                if let Some(parent) = target.parent() {
                    std::fs::create_dir_all(parent)
                        .map_err(|e| format!("cannot create {}: {e}", parent.display()))?;
                }
                std::fs::write(&target, bytes)
                    .map_err(|e| format!("cannot write `{path}`: {e}"))?;
                infos.push(FileInfo {
                    path: path.clone(),
                    sha256: sha256_hex(bytes),
                    size: bytes.len() as u64,
                });
            }
            infos.sort_by(|a, b| a.path.cmp(&b.path));
            let meta = format!(
                "{{\"name\":{},\"version\":{},\"entry\":{},\"entry-hash\":{},\"files\":{}{}}}\n",
                json::quoted(name),
                json::quoted(version),
                json::quoted(entry),
                json::quoted(&entry_hash),
                files_json(&infos),
                signature_json(&signature)
            );
            std::fs::write(staging.join("yev-package.json"), meta)
                .map_err(|e| format!("cannot write metadata: {e}"))?;
            std::fs::write(
                staging.join("yev-files.json"),
                format!("{{\"files\":{}}}\n", files_json(&infos)),
            )
            .map_err(|e| format!("cannot write file list: {e}"))?;
            if dest.exists() {
                return Err("already published".into());
            }
            std::fs::rename(&staging, &dest)
                .map_err(|e| format!("cannot move package into registry: {e}"))?;
            Ok(infos)
        })();
        match write_all {
            Ok(infos) => Response::json(
                201,
                format!(
                    "{{\"name\":{},\"version\":{},\"entry\":{},\"entry-hash\":{},\"files\":{}{}}}\n",
                    json::quoted(name),
                    json::quoted(version),
                    json::quoted(entry),
                    json::quoted(&entry_hash),
                    files_json(&infos),
                    signature_json(&signature)
                ),
            ),
            Err(e) if e == "already published" => {
                let _ = std::fs::remove_dir_all(&staging);
                Response::error(
                    409,
                    &format!("{name} {version} is already published; versions are immutable"),
                )
            }
            Err(e) => {
                let _ = std::fs::remove_dir_all(&staging);
                Response::error(500, &format!("publish failed: {e}"))
            }
        }
    }
}
