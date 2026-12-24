//! `yev-studio publish <project> <registry-url>`: the client half of
//! HTTP publishing. Mirrors `yevc publish`'s safety rules (declared
//! name/version/entry, package must check first, secrets and build
//! output never leave the machine) and POSTs the bundle to the
//! registry server.

use crate::http;
use crate::json;
use crate::registry::{
    is_secret_path, safe_package_path, valid_package_name, valid_version, MAX_FILES,
    MAX_FILE_BYTES, MAX_PACKAGE_BYTES,
};
use std::path::{Path, PathBuf};

pub struct Manifest {
    pub name: String,
    pub version: String,
    pub entry: String,
}

/// Parse the [package] name/version/entry from yev.toml. All three
/// must be declared, exactly as `yevc publish` requires.
pub fn read_manifest(dir: &Path) -> Result<Manifest, String> {
    let path = dir.join("yev.toml");
    let text = std::fs::read_to_string(&path)
        .map_err(|e| format!("cannot read {}: {e}", path.display()))?;
    let (mut name, mut version, mut entry) = (None, None, None);
    let mut section = String::new();
    for raw in text.lines() {
        let line = strip_comment(raw).trim();
        if line.is_empty() {
            continue;
        }
        if line.starts_with('[') && line.ends_with(']') {
            section = line[1..line.len() - 1].trim().to_string();
            continue;
        }
        if !(section.is_empty() || section == "package") {
            continue;
        }
        if let Some((key, value)) = line.split_once('=') {
            let value = toml_string(value);
            match key.trim().trim_matches(['"', '\'']) {
                "name" => name = Some(value),
                "version" => version = Some(value),
                "entry" => entry = Some(value),
                _ => {}
            }
        }
    }
    match (name, version, entry) {
        (Some(name), Some(version), Some(entry)) => Ok(Manifest {
            name,
            version,
            entry,
        }),
        _ => Err("yev.toml must declare name, version and entry in [package]".into()),
    }
}

fn strip_comment(line: &str) -> &str {
    let mut in_single = false;
    let mut in_double = false;
    let mut escaped = false;
    for (i, c) in line.char_indices() {
        if escaped {
            escaped = false;
            continue;
        }
        match c {
            '\\' if in_double => escaped = true,
            '\'' if !in_double => in_single = !in_single,
            '"' if !in_single => in_double = !in_double,
            '#' if !in_single && !in_double => return &line[..i],
            _ => {}
        }
    }
    line
}

fn toml_string(v: &str) -> String {
    let v = v.trim();
    if v.len() >= 2 && v.starts_with('\'') && v.ends_with('\'') {
        return v[1..v.len() - 1].to_string();
    }
    if v.len() >= 2 && v.starts_with('"') && v.ends_with('"') {
        let inner = &v[1..v.len() - 1];
        let mut out = String::new();
        let mut chars = inner.chars();
        while let Some(c) = chars.next() {
            if c == '\\' {
                match chars.next() {
                    Some('n') => out.push('\n'),
                    Some('t') => out.push('\t'),
                    Some('r') => out.push('\r'),
                    Some(other) => out.push(other),
                    None => out.push('\\'),
                }
            } else {
                out.push(c);
            }
        }
        return out;
    }
    v.to_string()
}

/// Collect publishable project files: relative `/` paths, sorted,
/// skipping secrets, VCS data, build output and symlinks — the same
/// exclusions as `yevc publish`.
pub fn collect_project_files(dir: &Path) -> Result<Vec<(String, Vec<u8>)>, String> {
    fn walk(base: &Path, dir: &Path, out: &mut Vec<(String, Vec<u8>)>) -> Result<(), String> {
        let mut entries: Vec<_> = std::fs::read_dir(dir)
            .map_err(|e| format!("cannot read {}: {e}", dir.display()))?
            .collect::<Result<_, _>>()
            .map_err(|e| format!("cannot read {}: {e}", dir.display()))?;
        entries.sort_by_key(|e| e.file_name());
        for entry in entries {
            let name = entry.file_name().to_string_lossy().to_string();
            let file_type = entry
                .file_type()
                .map_err(|e| format!("cannot stat {}: {e}", entry.path().display()))?;
            if file_type.is_symlink()
                || name == ".git"
                || name == "build"
                || name == "target"
                || name == ".env"
                || name.starts_with(".env.")
                || name.ends_with(".keystore")
                || name.ends_with(".yevkey")
                || name.ends_with(".yevkey.pub")
                || name == "yev-package.json"
                || name == "yev-files.json"
            {
                continue;
            }
            let path = entry.path();
            if file_type.is_dir() {
                walk(base, &path, out)?;
            } else if file_type.is_file() {
                let rel = path
                    .strip_prefix(base)
                    .unwrap()
                    .to_string_lossy()
                    .replace('\\', "/");
                if is_secret_path(&rel) {
                    continue;
                }
                let bytes = std::fs::read(&path)
                    .map_err(|e| format!("cannot read {}: {e}", path.display()))?;
                out.push((rel, bytes));
            }
        }
        Ok(())
    }
    let mut files = Vec::new();
    walk(dir, dir, &mut files)?;
    files.sort_by(|a, b| a.0.cmp(&b.0));
    Ok(files)
}

/// Check the package with yevc before publishing, like
/// `yevc publish` does. `yevc doc` is the CLI surface that accepts a
/// library (no `main`) and fails on any checker error; its stdout is
/// discarded. (A package importing `pkg:` dependencies needs
/// YEV_REGISTRY set for this check, same as local publish.)
fn check_package(yevc: &Path, entry: &Path) -> Result<(), String> {
    let output = std::process::Command::new(yevc)
        .arg("doc")
        .arg(entry)
        .output()
        .map_err(|e| {
            format!(
                "cannot run {} to check the package: {e} (pass --yevc or --no-check)",
                yevc.display()
            )
        })?;
    if output.status.success() {
        Ok(())
    } else {
        Err(format!(
            "package does not check; not publishing:\n{}",
            String::from_utf8_lossy(&output.stderr).trim()
        ))
    }
}

/// Publish `project` to `registry_url`. Returns a human summary.
pub fn publish_project(
    project: &Path,
    registry_url: &str,
    token: Option<&str>,
    yevc: Option<&PathBuf>,
    sign_key: Option<&Path>,
) -> Result<String, String> {
    if !project.is_dir() {
        return Err(format!(
            "project directory {} does not exist",
            project.display()
        ));
    }
    let manifest = read_manifest(project)?;
    if !valid_package_name(&manifest.name) {
        return Err(format!(
            "invalid package name `{}` in yev.toml (letters, digits, `-`, `_` only)",
            manifest.name
        ));
    }
    if !valid_version(&manifest.version) {
        return Err(format!(
            "invalid version `{}` in yev.toml (no `/` or `..`)",
            manifest.version
        ));
    }
    if !safe_package_path(&manifest.entry) {
        return Err(format!(
            "entry `{}` in yev.toml must be a relative path inside the project",
            manifest.entry
        ));
    }
    let entry_path = project.join(&manifest.entry);
    if !entry_path.is_file() {
        return Err(format!("entry {} does not exist", entry_path.display()));
    }
    if let Some(yevc) = yevc {
        check_package(yevc, &entry_path)?;
    }
    let files = collect_project_files(project)?;
    if files.is_empty() || files.len() > MAX_FILES {
        return Err(format!(
            "project has {} publishable files (expected 1..={MAX_FILES})",
            files.len()
        ));
    }
    if !files.iter().any(|(p, _)| p == &manifest.entry) {
        return Err(format!(
            "entry `{}` would not be published (secret or excluded path?)",
            manifest.entry
        ));
    }
    let mut total = 0usize;
    for (path, bytes) in &files {
        if bytes.len() > MAX_FILE_BYTES {
            return Err(format!(
                "file `{path}` is over the {} MiB publish limit",
                MAX_FILE_BYTES / (1024 * 1024)
            ));
        }
        total += bytes.len();
    }
    if total > MAX_PACKAGE_BYTES {
        return Err(format!(
            "package is over the {} MiB publish limit",
            MAX_PACKAGE_BYTES / (1024 * 1024)
        ));
    }
    let files_json: Vec<String> = files
        .iter()
        .map(|(path, bytes)| {
            format!(
                "{{\"path\":{},\"content_base64\":{}}}",
                json::quoted(path),
                json::quoted(&crate::base64::encode(bytes))
            )
        })
        .collect();
    // Optional Ed25519 signing: the signature covers the package
    // identity and every file's SHA-256; the registry verifies it
    // before storing and clients verify it before caching.
    let (signature_fields, signed_note) = match sign_key {
        Some(key_path) => {
            let seed = crate::sign::load_signing_seed(key_path)?;
            let entry_bytes = &files.iter().find(|(p, _)| p == &manifest.entry).unwrap().1;
            let package_files: Vec<crate::sign::PackageFile> = files
                .iter()
                .map(|(path, bytes)| crate::sign::PackageFile {
                    path: path.clone(),
                    sha256: crate::hash::sha256_hex(bytes),
                    size: bytes.len() as u64,
                })
                .collect();
            let (public_key, signature) = crate::sign::sign_package(
                &seed,
                &manifest.name,
                &manifest.version,
                &manifest.entry,
                &crate::hash::fnv_hash(entry_bytes),
                &package_files,
            );
            (
                format!(
                    ",\"signing-alg\":\"ed25519\",\"signing-public-key\":{},\"signature\":{}",
                    json::quoted(&public_key),
                    json::quoted(&signature)
                ),
                format!(" (signed by {})", crate::sign::key_fingerprint(&public_key)),
            )
        }
        None => (String::new(), String::new()),
    };
    let body = format!(
        "{{\"name\":{},\"version\":{},\"entry\":{},\"files\":[{}]{}}}",
        json::quoted(&manifest.name),
        json::quoted(&manifest.version),
        json::quoted(&manifest.entry),
        files_json.join(","),
        signature_fields
    );
    let path = format!(
        "/packages/{}/{}",
        http::percent_encode_segment(&manifest.name),
        http::percent_encode_segment(&manifest.version)
    );
    let response = http::client_request(registry_url, "POST", &path, Some(body.as_bytes()), token)?;
    let text = String::from_utf8_lossy(&response.body).to_string();
    if response.status == 201 {
        Ok(format!(
            "published {} {} ({} files){} to {}",
            manifest.name,
            manifest.version,
            files.len(),
            signed_note,
            registry_url.trim_end_matches('/')
        ))
    } else {
        let detail = json::parse(&text)
            .ok()
            .and_then(|v| {
                v.get("error")
                    .and_then(json::Json::as_str)
                    .map(str::to_string)
            })
            .unwrap_or_else(|| text.trim().chars().take(200).collect());
        Err(format!("registry replied {}: {detail}", response.status))
    }
}
