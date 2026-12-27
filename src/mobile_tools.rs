//! `yevc mobile`: mobile project scaffolding and static checks.
//!
//! Scope, honestly: this module generates and validates the
//! declarative mobile layer of a YEV project — the `[mobile]`
//! section of `yev.toml`, `android/AndroidManifest.xml`,
//! `ios/Info.plist`, `ios/PrivacyInfo.xcprivacy`, a privacy report
//! and a release-readiness report (with an SBOM from the existing
//! `tools` SBOM generator). It does **not** build an APK/AAB or an
//! iOS archive/IPA: APK packaging lives in the compiler repo's
//! `scripts/build_android.py` (Android SDK/NDK + your own release
//! keystore), there is no AAB bundler yet, and iOS archives require
//! macOS + Xcode + an Apple Developer account. `mobile release`
//! reports exactly those gaps instead of pretending otherwise.
//!
//! The checks are static and declaration-based: they scan the
//! manifest declarations and the `.yev` sources for cleartext HTTP,
//! embedded secrets, sensitive data in notifications, permissions
//! without a stated reason, and a missing privacy inventory. They
//! cannot prove what the app does at runtime, and the privacy
//! report is only as truthful as the declarations in `yev.toml`.

use std::collections::BTreeSet;
use std::path::{Path, PathBuf};
use std::process::ExitCode;

use crate::tools;

#[derive(Debug)]
pub struct MobileError {
    pub code: u8,
    pub message: String,
}

impl MobileError {
    fn refused(message: impl Into<String>) -> Self {
        MobileError {
            code: 1,
            message: message.into(),
        }
    }
    fn io(message: impl Into<String>) -> Self {
        MobileError {
            code: 2,
            message: message.into(),
        }
    }
}

type MResult<T> = Result<T, MobileError>;

#[derive(Debug, Clone)]
pub struct Finding {
    /// "error" or "warning" (same severities as `yevc audit`).
    pub severity: &'static str,
    pub code: &'static str,
    pub message: String,
}

impl Finding {
    fn error(code: &'static str, message: String) -> Self {
        Finding {
            severity: "error",
            code,
            message,
        }
    }
    fn warning(code: &'static str, message: String) -> Self {
        Finding {
            severity: "warning",
            code,
            message,
        }
    }
}

#[derive(Debug, Clone)]
pub struct Permission {
    pub name: String,
    pub reason: String,
}

#[derive(Debug, Clone)]
pub struct DataDecl {
    pub name: String,
    /// `purpose | linked=yes|no | shared=yes|no | tracking=yes|no`
    /// (the flags are optional; unknown stays unknown, never guessed).
    pub declaration: String,
}

#[derive(Debug, Clone, Default)]
pub struct MobileConfig {
    pub package_name: String,
    pub version: String,
    pub entry: String,
    pub display_name: String,
    pub id: String,
    pub application_id: String,
    pub bundle_id: String,
    pub platforms: Vec<String>,
    pub min_android: Option<String>,
    pub target_android: Option<String>,
    pub min_ios: Option<String>,
    pub permissions: Vec<Permission>,
    pub data: Vec<DataDecl>,
    pub has_mobile_section: bool,
    pub has_privacy_section: bool,
}

impl MobileConfig {
    fn app_id(&self) -> &str {
        if !self.application_id.is_empty() {
            &self.application_id
        } else {
            &self.id
        }
    }
    fn ios_id(&self) -> &str {
        if !self.bundle_id.is_empty() {
            &self.bundle_id
        } else {
            &self.id
        }
    }
    fn min_android_sdk(&self) -> u32 {
        self.min_android
            .as_deref()
            .and_then(|v| v.trim().parse().ok())
            .unwrap_or(24)
    }
    fn target_android_sdk(&self) -> u32 {
        self.target_android
            .as_deref()
            .and_then(|v| v.trim().parse().ok())
            .unwrap_or(34)
    }
    fn min_ios_version(&self) -> &str {
        self.min_ios.as_deref().unwrap_or("15.0")
    }
    fn has_platform(&self, platform: &str) -> bool {
        self.platforms.iter().any(|p| p == platform)
    }
}

// ---------------------------------------------------------------------
// Permission / data catalogues
// ---------------------------------------------------------------------

pub struct PermissionInfo {
    pub android: &'static [&'static str],
    pub ios_usage_key: Option<&'static str>,
    /// Privacy-inventory data type this permission normally implies.
    pub implied_data: Option<&'static str>,
    pub dangerous: bool,
}

fn normalize_permission(name: &str) -> String {
    let n = name.trim().to_lowercase().replace('-', "_");
    match n.as_str() {
        "push_notifications" | "push" | "notification" => "notifications".to_string(),
        "precise_location" | "fine_location" => "location_precise".to_string(),
        "approximate_location" | "coarse_location" => "location_approximate".to_string(),
        "photo_library" | "photos_library" | "media_images" => "photos".to_string(),
        "record_audio" | "mic" => "microphone".to_string(),
        "face_id" | "fingerprint" => "biometrics".to_string(),
        "network" => "internet".to_string(),
        _ => n,
    }
}

pub fn permission_info(name: &str) -> Option<PermissionInfo> {
    let info = match normalize_permission(name).as_str() {
        "internet" => PermissionInfo {
            android: &["android.permission.INTERNET"],
            ios_usage_key: None,
            implied_data: None,
            dangerous: false,
        },
        "notifications" => PermissionInfo {
            android: &["android.permission.POST_NOTIFICATIONS"],
            ios_usage_key: None,
            implied_data: None,
            dangerous: false,
        },
        "camera" => PermissionInfo {
            android: &["android.permission.CAMERA"],
            ios_usage_key: Some("NSCameraUsageDescription"),
            implied_data: Some("photos"),
            dangerous: false,
        },
        "microphone" => PermissionInfo {
            android: &["android.permission.RECORD_AUDIO"],
            ios_usage_key: Some("NSMicrophoneUsageDescription"),
            implied_data: Some("audio"),
            dangerous: false,
        },
        "location" | "location_precise" => PermissionInfo {
            android: &[
                "android.permission.ACCESS_FINE_LOCATION",
                "android.permission.ACCESS_COARSE_LOCATION",
            ],
            ios_usage_key: Some("NSLocationWhenInUseUsageDescription"),
            implied_data: Some("precise_location"),
            dangerous: false,
        },
        "location_approximate" => PermissionInfo {
            android: &["android.permission.ACCESS_COARSE_LOCATION"],
            ios_usage_key: Some("NSLocationWhenInUseUsageDescription"),
            implied_data: Some("coarse_location"),
            dangerous: false,
        },
        "photos" => PermissionInfo {
            android: &["android.permission.READ_MEDIA_IMAGES"],
            ios_usage_key: Some("NSPhotoLibraryUsageDescription"),
            implied_data: Some("photos"),
            dangerous: false,
        },
        "contacts" => PermissionInfo {
            android: &["android.permission.READ_CONTACTS"],
            ios_usage_key: Some("NSContactsUsageDescription"),
            implied_data: Some("contacts"),
            dangerous: false,
        },
        "calendar" => PermissionInfo {
            android: &["android.permission.READ_CALENDAR"],
            ios_usage_key: Some("NSCalendarsUsageDescription"),
            implied_data: Some("calendar"),
            dangerous: false,
        },
        "bluetooth" => PermissionInfo {
            android: &["android.permission.BLUETOOTH_CONNECT"],
            ios_usage_key: Some("NSBluetoothAlwaysUsageDescription"),
            implied_data: None,
            dangerous: false,
        },
        "health" => PermissionInfo {
            // Health Connect permissions are per data type; there is
            // no single manifest permission to emit honestly.
            android: &[],
            ios_usage_key: Some("NSHealthShareUsageDescription"),
            implied_data: Some("health"),
            dangerous: false,
        },
        "biometrics" => PermissionInfo {
            android: &["android.permission.USE_BIOMETRIC"],
            ios_usage_key: Some("NSFaceIDUsageDescription"),
            implied_data: None,
            dangerous: false,
        },
        "nfc" => PermissionInfo {
            android: &["android.permission.NFC"],
            ios_usage_key: Some("NFCReaderUsageDescription"),
            implied_data: None,
            dangerous: false,
        },
        "files" | "storage" => PermissionInfo {
            // The system file picker (SAF / document picker) needs
            // no broad storage permission; emitting one would be a
            // store-review problem, so none is generated.
            android: &[],
            ios_usage_key: None,
            implied_data: Some("files"),
            dangerous: false,
        },
        "sms" => PermissionInfo {
            android: &["android.permission.READ_SMS"],
            ios_usage_key: None,
            implied_data: Some("sms"),
            dangerous: true,
        },
        "call_log" => PermissionInfo {
            android: &["android.permission.READ_CALL_LOG"],
            ios_usage_key: None,
            implied_data: Some("call_log"),
            dangerous: true,
        },
        "background_location" => PermissionInfo {
            android: &["android.permission.ACCESS_BACKGROUND_LOCATION"],
            ios_usage_key: Some("NSLocationAlwaysAndWhenInUseUsageDescription"),
            implied_data: Some("precise_location"),
            dangerous: true,
        },
        _ => return None,
    };
    Some(info)
}

/// Apple `NSPrivacyCollectedDataType*` value for a declared data
/// type, when one exists. Unknown types stay unmapped (reported as
/// such) instead of being silently dropped or invented.
fn apple_data_type(name: &str) -> Option<&'static str> {
    Some(match name {
        "account_email" | "email" => "NSPrivacyCollectedDataTypeEmailAddress",
        "account_name" | "name" => "NSPrivacyCollectedDataTypeName",
        "phone" | "phone_number" => "NSPrivacyCollectedDataTypePhoneNumber",
        "precise_location" => "NSPrivacyCollectedDataTypePreciseLocation",
        "coarse_location" => "NSPrivacyCollectedDataTypeCoarseLocation",
        "photos" | "videos" => "NSPrivacyCollectedDataTypePhotosorVideos",
        "audio" => "NSPrivacyCollectedDataTypeAudioData",
        "contacts" => "NSPrivacyCollectedDataTypeContacts",
        "health" => "NSPrivacyCollectedDataTypeHealth",
        "device_id" => "NSPrivacyCollectedDataTypeDeviceID",
        "user_id" => "NSPrivacyCollectedDataTypeUserID",
        "app_usage" | "usage" => "NSPrivacyCollectedDataTypeProductInteraction",
        "crash_data" | "crashes" => "NSPrivacyCollectedDataTypeCrashData",
        "diagnostics" | "performance" => "NSPrivacyCollectedDataTypePerformanceData",
        "purchase_history" | "purchases" => "NSPrivacyCollectedDataTypePurchaseHistory",
        "payment" | "payment_info" => "NSPrivacyCollectedDataTypePaymentInfo",
        "search_history" => "NSPrivacyCollectedDataTypeSearchHistory",
        "browsing_history" => "NSPrivacyCollectedDataTypeBrowsingHistory",
        "files" | "documents" => "NSPrivacyCollectedDataTypeOtherUserContent",
        "messages" | "sms" => "NSPrivacyCollectedDataTypeOtherUserContent",
        "calendar" => "NSPrivacyCollectedDataTypeOtherDataTypes",
        "address" => "NSPrivacyCollectedDataTypePhysicalAddress",
        _ => return None,
    })
}

fn known_data_type(name: &str) -> bool {
    apple_data_type(name).is_some()
        || matches!(name, "call_log" | "advertising_id" | "ip_address" | "other")
}

// ---------------------------------------------------------------------
// Identifiers
// ---------------------------------------------------------------------

/// Android `applicationId`: at least two dot-separated segments,
/// each starting with a letter, then letters/digits/underscores.
pub fn valid_android_id(id: &str) -> bool {
    let segments: Vec<&str> = id.split('.').collect();
    segments.len() >= 2
        && id.len() <= 255
        && segments.iter().all(|seg| {
            !seg.is_empty()
                && seg.chars().next().is_some_and(|c| c.is_ascii_alphabetic())
                && seg.chars().all(|c| c.is_ascii_alphanumeric() || c == '_')
        })
}

/// iOS bundle identifier: at least two dot-separated segments of
/// letters/digits/hyphens (no underscores, per Apple), no segment
/// starting or ending with a hyphen.
pub fn valid_ios_id(id: &str) -> bool {
    let segments: Vec<&str> = id.split('.').collect();
    segments.len() >= 2
        && id.len() <= 255
        && segments.iter().all(|seg| {
            !seg.is_empty()
                && !seg.starts_with('-')
                && !seg.ends_with('-')
                && seg.chars().all(|c| c.is_ascii_alphanumeric() || c == '-')
        })
}

/// An id usable unchanged on both platforms (what `mobile init`
/// requires for `--id`).
pub fn valid_common_id(id: &str) -> bool {
    valid_android_id(id) && valid_ios_id(id)
}

/// Package name for `[package]`: a valid YEV package name derived
/// from the display name, falling back to the id's last segment
/// (e.g. for an Arabic display name with no ASCII letters).
fn package_name_for(display_name: &str, id: &str) -> String {
    let mut slug = String::new();
    for c in display_name.chars() {
        if c.is_ascii_alphanumeric() {
            slug.push(c.to_ascii_lowercase());
        } else if !slug.is_empty() && !slug.ends_with('-') {
            slug.push('-');
        }
    }
    let slug = slug.trim_matches('-').to_string();
    if tools::valid_package_name(&slug) && !slug.chars().next().is_some_and(|c| c.is_ascii_digit())
    {
        return slug;
    }
    let last = id.rsplit('.').next().unwrap_or("app").to_lowercase();
    let last: String = last
        .chars()
        .filter(|c| c.is_ascii_alphanumeric() || *c == '-' || *c == '_')
        .collect();
    if tools::valid_package_name(&last) {
        last
    } else {
        "app".to_string()
    }
}

// ---------------------------------------------------------------------
// yev.toml [mobile] parsing (same TOML subset as tools::parse_manifest)
// ---------------------------------------------------------------------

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

/// Quoted strings inside a TOML array literal `["a", 'b']`; a bare
/// comma-separated value is also accepted.
fn toml_string_list(v: &str) -> Vec<String> {
    let v = v.trim();
    if !(v.starts_with('[') && v.ends_with(']')) {
        return v
            .split(',')
            .map(toml_string)
            .filter(|s| !s.is_empty())
            .collect();
    }
    let inner = &v[1..v.len() - 1];
    let mut out = Vec::new();
    let mut chars = inner.chars().peekable();
    while let Some(c) = chars.next() {
        if c == '"' || c == '\'' {
            let quote = c;
            let mut item = String::new();
            let mut escaped = false;
            for c in chars.by_ref() {
                if escaped {
                    item.push(match c {
                        'n' => '\n',
                        't' => '\t',
                        'r' => '\r',
                        other => other,
                    });
                    escaped = false;
                } else if c == '\\' && quote == '"' {
                    escaped = true;
                } else if c == quote {
                    break;
                } else {
                    item.push(c);
                }
            }
            out.push(item);
        }
    }
    out
}

fn upsert_permission(cfg: &mut MobileConfig, name: &str, reason: &str) {
    let name = normalize_permission(name);
    if let Some(existing) = cfg.permissions.iter_mut().find(|p| p.name == name) {
        if !reason.trim().is_empty() {
            existing.reason = reason.to_string();
        }
    } else {
        cfg.permissions.push(Permission {
            name,
            reason: reason.to_string(),
        });
    }
}

fn upsert_data(cfg: &mut MobileConfig, name: &str, declaration: &str) {
    let name = name.trim().to_lowercase().replace('-', "_");
    if name.is_empty() {
        return;
    }
    if let Some(existing) = cfg.data.iter_mut().find(|d| d.name == name) {
        if !declaration.trim().is_empty() {
            existing.declaration = declaration.to_string();
        }
    } else {
        cfg.data.push(DataDecl {
            name,
            declaration: declaration.to_string(),
        });
    }
}

pub fn parse_mobile_config(text: &str) -> Result<MobileConfig, String> {
    let mut cfg = MobileConfig {
        package_name: "app".to_string(),
        version: "0.1.0".to_string(),
        entry: "src/main.yev".to_string(),
        ..MobileConfig::default()
    };
    let mut section = String::new();
    for (lineno, raw) in text.lines().enumerate() {
        let line = strip_comment(raw).trim();
        if line.is_empty() {
            continue;
        }
        if line.starts_with('[') {
            if !line.ends_with(']') {
                return Err(format!("yev.toml:{}: malformed section header", lineno + 1));
            }
            section = line[1..line.len() - 1].trim().to_string();
            if section == "mobile" {
                cfg.has_mobile_section = true;
            }
            if section == "mobile.privacy" || section == "mobile.data" {
                cfg.has_privacy_section = true;
            }
            continue;
        }
        let Some((k, v)) = line.split_once('=') else {
            return Err(format!("yev.toml:{}: expected `key = value`", lineno + 1));
        };
        let key = toml_string(k);
        match section.as_str() {
            "" | "package" => match key.as_str() {
                "name" => cfg.package_name = toml_string(v),
                "version" => cfg.version = toml_string(v),
                "entry" => cfg.entry = toml_string(v),
                _ => {}
            },
            "mobile" => match key.as_str() {
                "name" | "display_name" => cfg.display_name = toml_string(v),
                "id" => cfg.id = toml_string(v),
                "application_id" | "applicationId" => cfg.application_id = toml_string(v),
                "bundle_id" | "bundleId" | "bundle_identifier" => cfg.bundle_id = toml_string(v),
                "platforms" => {
                    cfg.platforms = toml_string_list(v)
                        .iter()
                        .map(|p| p.trim().to_lowercase())
                        .collect()
                }
                "min_android" | "minAndroid" => cfg.min_android = Some(toml_string(v)),
                "target_android" | "targetAndroid" => cfg.target_android = Some(toml_string(v)),
                "min_ios" | "minIOS" | "min_ios_version" => cfg.min_ios = Some(toml_string(v)),
                // Array form declares permissions without reasons;
                // `mobile check` flags those until reasons are
                // added under [mobile.permissions].
                "permissions" => {
                    for name in toml_string_list(v) {
                        cfg.permissions.push(Permission {
                            name: normalize_permission(&name),
                            reason: String::new(),
                        });
                    }
                }
                "data" | "privacy_data" => {
                    cfg.has_privacy_section = true;
                    for name in toml_string_list(v) {
                        upsert_data(&mut cfg, &name, "");
                    }
                }
                _ => {}
            },
            "mobile.permissions" | "mobile.permission_reasons" => {
                upsert_permission(&mut cfg, &key, &toml_string(v));
            }
            "mobile.privacy" | "mobile.data" => {
                if key == "inventory" || key == "data" {
                    for name in toml_string_list(v) {
                        upsert_data(&mut cfg, &name, "");
                    }
                } else {
                    upsert_data(&mut cfg, &key, &toml_string(v));
                }
            }
            _ => {}
        }
    }
    if cfg.display_name.is_empty() {
        cfg.display_name = cfg.package_name.clone();
    }
    Ok(cfg)
}

fn load_config(dir: &Path) -> MResult<MobileConfig> {
    if !dir.is_dir() {
        return Err(MobileError::io(format!(
            "{} is not a project directory",
            dir.display()
        )));
    }
    let toml_path = dir.join("yev.toml");
    let text = std::fs::read_to_string(&toml_path)
        .map_err(|e| MobileError::io(format!("cannot read {}: {e}", toml_path.display())))?;
    parse_mobile_config(&text).map_err(MobileError::io)
}

fn xml_escape(s: &str) -> String {
    let mut out = String::new();
    for c in s.chars() {
        match c {
            '&' => out.push_str("&amp;"),
            '<' => out.push_str("&lt;"),
            '>' => out.push_str("&gt;"),
            '"' => out.push_str("&quot;"),
            '\'' => out.push_str("&apos;"),
            c if (c as u32) < 0x20 && c != '\t' && c != '\n' => {}
            c => out.push(c),
        }
    }
    out
}

/// XML comment text: `--` is illegal inside comments.
fn xml_comment(s: &str) -> String {
    xml_escape(&s.replace("--", "- -"))
}

fn toml_escape(s: &str) -> String {
    tools::json_escape(s)
}

fn json_string_list(items: &[String]) -> String {
    items
        .iter()
        .map(|i| format!("\"{}\"", tools::json_escape(i)))
        .collect::<Vec<_>>()
        .join(",")
}

// ---------------------------------------------------------------------
// Platform file generation (only declared permissions, with reasons)
// ---------------------------------------------------------------------

fn dedup_permissions(cfg: &MobileConfig) -> Vec<&Permission> {
    let mut seen = BTreeSet::new();
    cfg.permissions
        .iter()
        .filter(|p| seen.insert(p.name.clone()))
        .collect()
}

/// Refuse to generate platform files from declarations that would
/// produce a false or store-rejectable result.
fn ensure_generatable(cfg: &MobileConfig, platform: &str) -> MResult<()> {
    if !cfg.has_mobile_section {
        return Err(MobileError::refused(
            "yev.toml has no [mobile] section; run `yevc mobile init` or add one",
        ));
    }
    if !cfg.has_platform(platform) {
        return Err(MobileError::refused(format!(
            "platform `{platform}` is not declared in [mobile] platforms = [{}]; add it first",
            cfg.platforms.join(", ")
        )));
    }
    if platform == "android" && !valid_android_id(cfg.app_id()) {
        return Err(MobileError::refused(format!(
            "invalid applicationId `{}` (need at least two dot-separated segments, each starting with a letter, letters/digits/underscores only)",
            cfg.app_id()
        )));
    }
    if platform == "ios" && !valid_ios_id(cfg.ios_id()) {
        return Err(MobileError::refused(format!(
            "invalid BundleIdentifier `{}` (need at least two dot-separated segments of letters/digits/hyphens, no underscores)",
            cfg.ios_id()
        )));
    }
    for perm in dedup_permissions(cfg) {
        if permission_info(&perm.name).is_none() {
            return Err(MobileError::refused(format!(
                "unknown permission `{}` in [mobile.permissions]; refusing to invent a platform permission for it",
                perm.name
            )));
        }
        if perm.reason.trim().is_empty() {
            return Err(MobileError::refused(format!(
                "permission `{}` has no reason in [mobile.permissions]; every permission needs a user-facing reason",
                perm.name
            )));
        }
    }
    if platform == "ios" && cfg.data.is_empty() {
        return Err(MobileError::refused(
            "privacy inventory is missing ([mobile.privacy] is empty); refusing to generate a PrivacyInfo.xcprivacy that claims no data is collected",
        ));
    }
    Ok(())
}

pub fn android_manifest(cfg: &MobileConfig) -> String {
    let mut out = String::new();
    out.push_str("<?xml version=\"1.0\" encoding=\"utf-8\"?>\n");
    out.push_str(
        "<!-- Generated by `yevc mobile android` from yev.toml [mobile].\n     Only permissions declared there (each with a reason) appear below. -->\n",
    );
    out.push_str(&format!(
        "<manifest xmlns:android=\"http://schemas.android.com/apk/res/android\"\n    package=\"{}\"\n    android:versionCode=\"1\"\n    android:versionName=\"{}\">\n",
        xml_escape(cfg.app_id()),
        xml_escape(&cfg.version)
    ));
    out.push_str(&format!(
        "    <uses-sdk android:minSdkVersion=\"{}\" android:targetSdkVersion=\"{}\" />\n",
        cfg.min_android_sdk(),
        cfg.target_android_sdk()
    ));
    for perm in dedup_permissions(cfg) {
        let Some(info) = permission_info(&perm.name) else {
            continue;
        };
        if info.android.is_empty() {
            out.push_str(&format!(
                "    <!-- {}: no single Android manifest permission ({}); declared reason: {} -->\n",
                xml_comment(&perm.name),
                if perm.name == "health" {
                    "Health Connect permissions are per data type"
                } else {
                    "the system file picker needs no broad storage permission"
                },
                xml_comment(perm.reason.trim())
            ));
            continue;
        }
        for android_perm in info.android {
            out.push_str(&format!(
                "    <!-- {}: {} -->\n    <uses-permission android:name=\"{}\" />\n",
                xml_comment(&perm.name),
                xml_comment(perm.reason.trim()),
                android_perm
            ));
        }
    }
    out.push_str(&format!(
        "    <application android:label=\"{}\" android:hasCode=\"false\"\n        android:allowBackup=\"false\" android:usesCleartextTraffic=\"false\">\n",
        xml_escape(&cfg.display_name)
    ));
    out.push_str(
        "        <activity android:name=\"android.app.NativeActivity\"\n            android:exported=\"true\"\n            android:configChanges=\"orientation|keyboardHidden|screenSize\">\n            <meta-data android:name=\"android.app.lib_name\" android:value=\"yev\" />\n            <intent-filter>\n                <action android:name=\"android.intent.action.MAIN\" />\n                <category android:name=\"android.intent.category.LAUNCHER\" />\n            </intent-filter>\n        </activity>\n    </application>\n</manifest>\n",
    );
    out
}

pub fn ios_info_plist(cfg: &MobileConfig) -> String {
    let mut out = String::new();
    out.push_str("<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n");
    out.push_str(
        "<!DOCTYPE plist PUBLIC \"-//Apple//DTD PLIST 1.0//EN\" \"http://www.apple.com/DTDs/PropertyList-1.0.dtd\">\n",
    );
    out.push_str("<!-- Generated by `yevc mobile ios` from yev.toml [mobile].\n     Usage descriptions come from the declared permission reasons. -->\n");
    out.push_str("<plist version=\"1.0\">\n<dict>\n");
    let mut entry = |key: &str, value: &str| {
        out.push_str(&format!(
            "    <key>{}</key>\n    <string>{}</string>\n",
            xml_escape(key),
            xml_escape(value)
        ));
    };
    entry("CFBundleDisplayName", &cfg.display_name);
    entry("CFBundleName", &cfg.display_name);
    entry("CFBundleIdentifier", cfg.ios_id());
    entry("CFBundleShortVersionString", &cfg.version);
    entry("CFBundleVersion", "1");
    entry("CFBundlePackageType", "APPL");
    entry("MinimumOSVersion", cfg.min_ios_version());
    for perm in dedup_permissions(cfg) {
        if let Some(info) = permission_info(&perm.name) {
            if let Some(usage_key) = info.ios_usage_key {
                entry(usage_key, perm.reason.trim());
            }
        }
    }
    out.push_str(
        "    <key>NSAppTransportSecurity</key>\n    <dict>\n        <key>NSAllowsArbitraryLoads</key>\n        <false/>\n    </dict>\n",
    );
    out.push_str("</dict>\n</plist>\n");
    out
}

/// Parse `purpose | linked=yes | shared=no | tracking=no`.
fn data_flags(declaration: &str) -> (String, Option<bool>, Option<bool>, Option<bool>) {
    let mut parts = declaration.split('|');
    let purpose = parts.next().unwrap_or("").trim().to_string();
    let (mut linked, mut shared, mut tracking) = (None, None, None);
    for part in parts {
        if let Some((k, v)) = part.split_once('=') {
            let value = match v.trim().to_lowercase().as_str() {
                "yes" | "true" => Some(true),
                "no" | "false" => Some(false),
                _ => None,
            };
            match k.trim() {
                "linked" => linked = value,
                "shared" => shared = value,
                "tracking" => tracking = value,
                _ => {}
            }
        }
    }
    (purpose, linked, shared, tracking)
}

pub fn ios_privacy_manifest(cfg: &MobileConfig) -> String {
    let tracking = cfg
        .data
        .iter()
        .any(|d| data_flags(&d.declaration).3 == Some(true));
    let mut out = String::new();
    out.push_str("<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n");
    out.push_str(
        "<!DOCTYPE plist PUBLIC \"-//Apple//DTD PLIST 1.0//EN\" \"http://www.apple.com/DTDs/PropertyList-1.0.dtd\">\n",
    );
    out.push_str("<!-- Generated by `yevc mobile ios` from yev.toml [mobile.privacy].\n     This reflects your declarations only; verify it against what the\n     app and its SDKs actually collect before submitting. -->\n");
    out.push_str("<plist version=\"1.0\">\n<dict>\n");
    out.push_str(&format!(
        "    <key>NSPrivacyTracking</key>\n    <{}/>\n",
        if tracking { "true" } else { "false" }
    ));
    out.push_str("    <key>NSPrivacyTrackingDomains</key>\n    <array/>\n");
    out.push_str("    <key>NSPrivacyCollectedDataTypes</key>\n    <array>\n");
    for data in &cfg.data {
        let Some(apple_type) = apple_data_type(&data.name) else {
            out.push_str(&format!(
                "        <!-- {}: no NSPrivacyCollectedDataType mapping; declare it manually in the App Store privacy questionnaire -->\n",
                xml_comment(&data.name)
            ));
            continue;
        };
        let (_, linked, _shared, data_tracking) = data_flags(&data.declaration);
        out.push_str("        <dict>\n");
        out.push_str(&format!(
            "            <key>NSPrivacyCollectedDataType</key>\n            <string>{apple_type}</string>\n"
        ));
        out.push_str(&format!(
            "            <key>NSPrivacyCollectedDataTypeLinked</key>\n            <{}/>\n",
            if linked == Some(true) {
                "true"
            } else {
                "false"
            }
        ));
        out.push_str(&format!(
            "            <key>NSPrivacyCollectedDataTypeTracking</key>\n            <{}/>\n",
            if data_tracking == Some(true) {
                "true"
            } else {
                "false"
            }
        ));
        out.push_str(
            "            <key>NSPrivacyCollectedDataTypePurposes</key>\n            <array>\n                <string>NSPrivacyCollectedDataTypePurposeAppFunctionality</string>\n            </array>\n        </dict>\n",
        );
    }
    out.push_str("    </array>\n");
    out.push_str(
        "    <!-- Required-reason APIs are not declared here: add\n         NSPrivacyAccessedAPITypes entries for any your code/SDKs use. -->\n    <key>NSPrivacyAccessedAPITypes</key>\n    <array/>\n",
    );
    out.push_str("</dict>\n</plist>\n");
    out
}

fn write_file(path: &Path, content: &str) -> MResult<()> {
    if let Some(parent) = path.parent() {
        std::fs::create_dir_all(parent)
            .map_err(|e| MobileError::io(format!("cannot create {}: {e}", parent.display())))?;
    }
    std::fs::write(path, content)
        .map_err(|e| MobileError::io(format!("cannot write {}: {e}", path.display())))
}

fn generate_android(dir: &Path, cfg: &MobileConfig) -> MResult<Vec<String>> {
    ensure_generatable(cfg, "android")?;
    write_file(
        &dir.join("android/AndroidManifest.xml"),
        &android_manifest(cfg),
    )?;
    Ok(vec!["android/AndroidManifest.xml".to_string()])
}

fn generate_ios(dir: &Path, cfg: &MobileConfig) -> MResult<Vec<String>> {
    ensure_generatable(cfg, "ios")?;
    write_file(&dir.join("ios/Info.plist"), &ios_info_plist(cfg))?;
    write_file(
        &dir.join("ios/PrivacyInfo.xcprivacy"),
        &ios_privacy_manifest(cfg),
    )?;
    Ok(vec![
        "ios/Info.plist".to_string(),
        "ios/PrivacyInfo.xcprivacy".to_string(),
    ])
}

// ---------------------------------------------------------------------
// `mobile check`: static, declaration + source scan
// ---------------------------------------------------------------------

const CLEARTEXT_ALLOWLIST: &[&str] = &[
    "localhost",
    "127.0.0.1",
    "[::1]",
    "schemas.android.com",
    "www.w3.org",
    "www.apple.com",
];

fn cleartext_hosts(line: &str) -> Vec<String> {
    let mut hosts = Vec::new();
    let mut rest = line;
    while let Some(pos) = rest.find("http://") {
        let after = &rest[pos + "http://".len()..];
        let host: String = after
            .chars()
            .take_while(|c| !matches!(c, '/' | '"' | '\'' | ' ' | '\t' | ')' | '>' | '<'))
            .collect();
        let host = host
            .rsplit('@')
            .next()
            .unwrap_or("")
            .split(':')
            .next()
            .unwrap_or("")
            .to_lowercase();
        if !host.is_empty() && !CLEARTEXT_ALLOWLIST.contains(&host.as_str()) {
            hosts.push(host);
        }
        rest = after;
    }
    hosts
}

fn quoted_literals(s: &str) -> Vec<String> {
    let mut out = Vec::new();
    let mut chars = s.chars();
    while let Some(c) = chars.next() {
        if c == '"' || c == '\'' {
            let mut item = String::new();
            let mut escaped = false;
            for c in chars.by_ref() {
                if escaped {
                    item.push(c);
                    escaped = false;
                } else if c == '\\' {
                    escaped = true;
                } else if c == '"' || c == '\'' {
                    break;
                } else {
                    item.push(c);
                }
            }
            out.push(item);
        }
    }
    out
}

/// Kind of embedded secret on this line, if any. The secret value
/// itself is never returned or printed.
fn secret_kind(line: &str) -> Option<&'static str> {
    let lower = line.to_lowercase();
    if lower.contains("-----begin") && lower.contains("private key-----") {
        return Some("private key block");
    }
    for (prefix, kind) in [
        ("ghp_", "GitHub token"),
        ("github_pat_", "GitHub token"),
        ("sk_live_", "live secret key"),
        ("rk_live_", "live secret key"),
        ("xoxb-", "Slack token"),
        ("xoxp-", "Slack token"),
        ("aiza", "Google API key"),
    ] {
        if let Some(pos) = lower.find(prefix) {
            let tail: String = lower[pos + prefix.len()..]
                .chars()
                .take_while(|c| c.is_ascii_alphanumeric() || *c == '_' || *c == '-')
                .collect();
            if tail.len() >= 16 {
                return Some(kind);
            }
        }
    }
    if let Some(pos) = line.find("AKIA") {
        let tail: String = line[pos + 4..]
            .chars()
            .take_while(|c| c.is_ascii_uppercase() || c.is_ascii_digit())
            .collect();
        if tail.len() >= 16 {
            return Some("AWS access key id");
        }
    }
    const SECRET_KEYS: &[&str] = &[
        "api_key",
        "apikey",
        "api_secret",
        "client_secret",
        "access_token",
        "auth_token",
        "private_key",
        "password",
        "passwd",
        "secret",
    ];
    for key in SECRET_KEYS {
        if let Some(pos) = lower.find(key) {
            // A secret *word* inside an assigned value (e.g. a
            // permission reason mentioning passwords) is not an
            // assignment of a credential.
            if let Some(eq) = lower.find('=') {
                let after_key = lower[pos + key.len()..].trim_start();
                let map_entry = after_key.starts_with("\":") || after_key.starts_with("':");
                if pos > eq && !map_entry {
                    continue;
                }
            }
            let after = &line[pos + key.len()..];
            let after_lower = after.to_lowercase();
            if !(after_lower.contains('=') || after_lower.contains(':')) {
                continue;
            }
            // Reading from the environment / a secret store is the
            // correct pattern, not an embedded secret.
            if after_lower.contains("env") || after_lower.contains("getenv") {
                continue;
            }
            for literal in quoted_literals(after) {
                let value = literal.trim().to_lowercase();
                let placeholder = value.is_empty()
                    || value.len() < 8
                    || value.contains("example")
                    || value.contains("changeme")
                    || value.contains("placeholder")
                    || value.contains("your_")
                    || value.contains("your-")
                    || value.contains("xxx")
                    || value.contains('<')
                    || value.contains("${")
                    || value.contains("redacted")
                    || value.contains("todo");
                if !placeholder {
                    return Some("hard-coded credential assigned in source");
                }
            }
        }
    }
    None
}

fn sensitive_notification(line: &str) -> bool {
    let lower = line.to_lowercase();
    if !(lower.contains("notif") || lower.contains("push_notification")) {
        return false;
    }
    const SENSITIVE: &[&str] = &[
        "password",
        "otp",
        "one_time_code",
        "one-time code",
        "verification_code",
        "verification code",
        "token",
        "secret",
        "card_number",
        "cvv",
        "iban",
        "ssn",
        "national_id",
        "diagnosis",
        "medical",
        "balance",
        "pin_code",
    ];
    SENSITIVE.iter().any(|word| lower.contains(word))
}

fn collect_source_files(dir: &Path, out: &mut Vec<PathBuf>) {
    let Ok(entries) = std::fs::read_dir(dir) else {
        return;
    };
    let mut paths: Vec<PathBuf> = entries.filter_map(|e| e.ok().map(|e| e.path())).collect();
    paths.sort();
    for path in paths {
        let name = path
            .file_name()
            .map(|n| n.to_string_lossy().to_string())
            .unwrap_or_default();
        if path.is_dir() {
            if !matches!(name.as_str(), ".git" | "build" | "target" | "mobile") {
                collect_source_files(&path, out);
            }
        } else if name.ends_with(".yev") || name == "yev.toml" {
            out.push(path);
        }
    }
}

fn scan_sources(dir: &Path, findings: &mut Vec<Finding>) {
    let mut files = Vec::new();
    collect_source_files(dir, &mut files);
    for file in files {
        let Ok(text) = std::fs::read_to_string(&file) else {
            continue;
        };
        let rel = file
            .strip_prefix(dir)
            .unwrap_or(&file)
            .to_string_lossy()
            .replace('\\', "/");
        for (index, line) in text.lines().enumerate() {
            let lineno = index + 1;
            if let Some(kind) = secret_kind(line) {
                findings.push(Finding::error(
                    "embedded-secret",
                    format!(
                        "{rel}:{lineno}: embedded secret ({kind}); move it to a secret store / environment and rotate it — the value is not printed here"
                    ),
                ));
            }
            if line.trim_start().starts_with("//") {
                continue;
            }
            for host in cleartext_hosts(line) {
                findings.push(Finding::error(
                    "cleartext-http",
                    format!(
                        "{rel}:{lineno}: cleartext http://{host} — use https:// (localhost and XML namespace hosts are allowed)"
                    ),
                ));
            }
            if sensitive_notification(line) {
                findings.push(Finding::error(
                    "sensitive-notification",
                    format!(
                        "{rel}:{lineno}: notification appears to carry sensitive data (password/OTP/token/card/health/...); notifications are visible on the lock screen — send a generic prompt instead"
                    ),
                ));
            }
        }
    }
}

fn plist_string_value(text: &str, key: &str) -> Option<String> {
    let needle = format!("<key>{key}</key>");
    let pos = text.find(&needle)? + needle.len();
    let rest = &text[pos..];
    let start = rest.find("<string>")? + "<string>".len();
    let end = rest[start..].find("</string>")? + start;
    Some(rest[start..end].trim().to_string())
}

pub fn check_project(dir: &Path, cfg: &MobileConfig) -> Vec<Finding> {
    let mut findings = Vec::new();
    let mut push = |severity: &'static str, code: &'static str, message: String| {
        findings.push(Finding {
            severity,
            code,
            message,
        });
    };

    if !cfg.has_mobile_section {
        push("error", 
            "mobile-section-missing",
            "yev.toml has no [mobile] section; run `yevc mobile init` or add [mobile] with id, platforms and [mobile.permissions]".to_string(),
        );
        scan_sources(dir, &mut findings);
        return findings;
    }
    if cfg.platforms.is_empty() {
        push("error", 
            "platforms-missing",
            "[mobile] platforms is empty; declare platforms = [\"android\", \"ios\"] (or one of them)".to_string(),
        );
    }
    for platform in &cfg.platforms {
        if !matches!(platform.as_str(), "android" | "ios") {
            push(
                "error",
                "unknown-platform",
                format!(
                    "unknown platform `{platform}` in [mobile] platforms (supported: android, ios)"
                ),
            );
        }
    }
    if cfg.has_platform("android") && !valid_android_id(cfg.app_id()) {
        push("error", 
            "invalid-application-id",
            format!(
                "invalid applicationId `{}` (at least two dot-separated segments, each starting with a letter, letters/digits/underscores only)",
                cfg.app_id()
            ),
        );
    }
    if cfg.has_platform("ios") && !valid_ios_id(cfg.ios_id()) {
        push("error", 
            "invalid-bundle-id",
            format!(
                "invalid BundleIdentifier `{}` (at least two dot-separated segments of letters/digits/hyphens, no underscores)",
                cfg.ios_id()
            ),
        );
    }
    match &cfg.min_android {
        None => {
            if cfg.has_platform("android") {
                push(
                    "warning",
                    "min-android-missing",
                    "min_android is not declared in [mobile]; generation defaults to API 24"
                        .to_string(),
                );
            }
        }
        Some(raw) => match raw.trim().parse::<u32>() {
            Ok(v) if (21..=35).contains(&v) => {
                if v < 24 {
                    push("warning", 
                        "min-android-old",
                        format!("min_android = {v} is very old; older APIs miss current permission/privacy behaviour"),
                    );
                }
            }
            _ => push(
                "error",
                "invalid-min-android",
                format!("min_android `{raw}` is not a supported Android API level (21-35)"),
            ),
        },
    }
    match &cfg.min_ios {
        None => {
            if cfg.has_platform("ios") {
                push(
                    "warning",
                    "min-ios-missing",
                    "min_ios is not declared in [mobile]; generation defaults to 15.0".to_string(),
                );
            }
        }
        Some(raw) => {
            let parts: Vec<&str> = raw.trim().split('.').collect();
            let valid = (1..=2).contains(&parts.len())
                && parts
                    .iter()
                    .all(|p| !p.is_empty() && p.chars().all(|c| c.is_ascii_digit()));
            if !valid {
                push(
                    "error",
                    "invalid-min-ios",
                    format!("min_ios `{raw}` is not a version like \"15.0\""),
                );
            }
        }
    }

    // Permissions: known, reasoned, not duplicated.
    let mut seen = BTreeSet::new();
    for perm in &cfg.permissions {
        if !seen.insert(perm.name.clone()) {
            push(
                "warning",
                "duplicate-permission",
                format!("permission `{}` is declared more than once", perm.name),
            );
            continue;
        }
        match permission_info(&perm.name) {
            None => push("error", 
                "unknown-permission",
                format!(
                    "unknown permission `{}` in [mobile.permissions]; refusing to guess its platform mapping",
                    perm.name
                ),
            ),
            Some(info) => {
                if info.dangerous {
                    push("warning", 
                        "dangerous-permission",
                        format!(
                            "permission `{}` is heavily restricted by the stores; expect extra review declarations or rejection without a core-use case",
                            perm.name
                        ),
                    );
                }
                if let Some(data) = info.implied_data {
                    if !cfg.data.iter().any(|d| d.name == data) {
                        push("warning", 
                            "privacy-inventory-incomplete",
                            format!(
                                "permission `{}` normally implies `{data}` data, but [mobile.privacy] does not declare it",
                                perm.name
                            ),
                        );
                    }
                }
            }
        }
        if perm.reason.trim().is_empty() {
            push("error", 
                "permission-without-reason",
                format!(
                    "permission `{}` has no reason; add `{} = \"why the user benefits\"` under [mobile.permissions]",
                    perm.name, perm.name
                ),
            );
        } else if perm.reason.trim().chars().count() < 12 {
            push("warning", 
                "permission-reason-vague",
                format!(
                    "permission `{}` reason is very short; store review expects a specific user-facing explanation",
                    perm.name
                ),
            );
        }
    }

    // Privacy inventory.
    if !cfg.has_privacy_section || cfg.data.is_empty() {
        push("error", 
            "privacy-inventory-missing",
            "privacy inventory is missing: declare collected data under [mobile.privacy] (one `type = \"purpose | linked=no | shared=no | tracking=no\"` per type), or the privacy report / PrivacyInfo.xcprivacy would falsely claim nothing is collected".to_string(),
        );
    }
    for data in &cfg.data {
        if data.declaration.trim().is_empty() {
            push("error", 
                "data-without-declaration",
                format!(
                    "data type `{}` is listed without a declaration; state its purpose and linked/shared/tracking flags",
                    data.name
                ),
            );
        }
        if !known_data_type(&data.name) {
            push("warning", 
                "unknown-data-type",
                format!(
                    "data type `{}` has no store mapping known to yevc; it will be reported verbatim and must be declared manually in the store questionnaires",
                    data.name
                ),
            );
        }
        let (_, linked, shared, tracking) = data_flags(&data.declaration);
        if linked.is_none() || shared.is_none() || tracking.is_none() {
            push("warning", 
                "data-flags-incomplete",
                format!(
                    "data type `{}` does not state all of linked=/shared=/tracking=; unknown is reported as unknown, not as \"no\"",
                    data.name
                ),
            );
        }
        if tracking == Some(true) {
            push("warning", 
                "tracking-declared",
                format!(
                    "data type `{}` is declared as used for tracking; iOS requires App Tracking Transparency consent and tracking domains before release",
                    data.name
                ),
            );
        }
    }

    let entry_path = dir.join(&cfg.entry);
    if !entry_path.is_file() {
        push(
            "error",
            "entry-missing",
            format!("entry {} does not exist", entry_path.display()),
        );
    }

    // Generated platform files vs declarations.
    if cfg.has_platform("android") {
        let manifest_path = dir.join("android/AndroidManifest.xml");
        match std::fs::read_to_string(&manifest_path) {
            Err(_) => push(
                "warning",
                "android-manifest-missing",
                "android/AndroidManifest.xml is missing; run `yevc mobile android <dir>`"
                    .to_string(),
            ),
            Ok(text) => {
                if text.contains("usesCleartextTraffic=\"true\"") {
                    push("error", 
                        "cleartext-traffic-enabled",
                        "android/AndroidManifest.xml sets usesCleartextTraffic=\"true\"; cleartext traffic must stay off".to_string(),
                    );
                }
                let declared: BTreeSet<&str> = dedup_permissions(cfg)
                    .iter()
                    .filter_map(|p| permission_info(&p.name))
                    .flat_map(|info| info.android.iter().copied())
                    .collect();
                let mut in_manifest = BTreeSet::new();
                let mut rest = text.as_str();
                while let Some(pos) = rest.find("android.permission.") {
                    let tail = &rest[pos..];
                    let name: String = tail
                        .chars()
                        .take_while(|c| c.is_ascii_alphanumeric() || *c == '.' || *c == '_')
                        .collect();
                    in_manifest.insert(name);
                    rest = &tail[1..];
                }
                for found in &in_manifest {
                    if !declared.contains(found.as_str()) {
                        push("error", 
                            "undeclared-permission",
                            format!(
                                "android/AndroidManifest.xml requests {found} but [mobile.permissions] does not declare it (with a reason)"
                            ),
                        );
                    }
                }
                for expected in &declared {
                    if !in_manifest.contains(*expected) {
                        push("warning", 
                            "manifest-out-of-sync",
                            format!(
                                "{expected} is declared in yev.toml but missing from android/AndroidManifest.xml; run `yevc mobile android <dir>`"
                            ),
                        );
                    }
                }
                if let Some(pos) = text.find("package=\"") {
                    let tail = &text[pos + "package=\"".len()..];
                    if let Some(end) = tail.find('"') {
                        let package = &tail[..end];
                        if package != cfg.app_id() {
                            push("warning", 
                                "manifest-id-mismatch",
                                format!(
                                    "android/AndroidManifest.xml package=\"{package}\" differs from applicationId `{}`",
                                    cfg.app_id()
                                ),
                            );
                        }
                    }
                }
            }
        }
    }
    if cfg.has_platform("ios") {
        let plist_path = dir.join("ios/Info.plist");
        match std::fs::read_to_string(&plist_path) {
            Err(_) => push(
                "warning",
                "ios-plist-missing",
                "ios/Info.plist is missing; run `yevc mobile ios <dir>`".to_string(),
            ),
            Ok(text) => {
                if text.contains("NSAllowsArbitraryLoads") {
                    if let Some(pos) = text.find("NSAllowsArbitraryLoads") {
                        let tail = &text[pos..text.len().min(pos + 200)];
                        if tail.contains("<true/>") {
                            push("error", 
                                "ats-disabled",
                                "ios/Info.plist sets NSAllowsArbitraryLoads=true; App Transport Security must stay on".to_string(),
                            );
                        }
                    }
                }
                for perm in dedup_permissions(cfg) {
                    if let Some(info) = permission_info(&perm.name) {
                        if let Some(usage_key) = info.ios_usage_key {
                            match plist_string_value(&text, usage_key) {
                                None => push("error", 
                                    "missing-usage-description",
                                    format!(
                                        "permission `{}` needs {usage_key} in ios/Info.plist (iOS crashes without it); run `yevc mobile ios <dir>`",
                                        perm.name
                                    ),
                                ),
                                Some(value) if value.trim().is_empty() => push("error", 
                                    "missing-usage-description",
                                    format!("{usage_key} in ios/Info.plist is empty"),
                                ),
                                _ => {}
                            }
                        }
                    }
                }
                if let Some(bundle) = plist_string_value(&text, "CFBundleIdentifier") {
                    if bundle != cfg.ios_id() {
                        push("warning", 
                            "plist-id-mismatch",
                            format!(
                                "ios/Info.plist CFBundleIdentifier `{bundle}` differs from BundleIdentifier `{}`",
                                cfg.ios_id()
                            ),
                        );
                    }
                }
            }
        }
        let privacy_path = dir.join("ios/PrivacyInfo.xcprivacy");
        match std::fs::read_to_string(&privacy_path) {
            Err(_) => push(
                "error",
                "privacy-manifest-missing",
                "ios/PrivacyInfo.xcprivacy is missing; run `yevc mobile ios <dir>`".to_string(),
            ),
            Ok(text) => {
                if !text.contains("NSPrivacyCollectedDataTypes") {
                    push("warning", 
                        "privacy-manifest-incomplete",
                        "ios/PrivacyInfo.xcprivacy has no NSPrivacyCollectedDataTypes; run `yevc mobile ios <dir>`".to_string(),
                    );
                }
            }
        }
    }

    scan_sources(dir, &mut findings);
    findings
}

// ---------------------------------------------------------------------
// `mobile init`
// ---------------------------------------------------------------------

pub struct InitOptions {
    pub name: String,
    pub id: String,
    pub platforms: Vec<String>,
    pub min_android: u32,
    pub min_ios: String,
    pub extra_permissions: Vec<(String, String)>,
}

pub struct InitReport {
    pub display_name: String,
    pub package_name: String,
    pub id: String,
    pub created: Vec<String>,
    pub kept: Vec<String>,
}

pub fn init_mobile(dir: &Path, options: &InitOptions) -> MResult<InitReport> {
    if dir.is_file() {
        return Err(MobileError::io(format!(
            "{} is a file, not a directory",
            dir.display()
        )));
    }
    if dir.join("yev.toml").exists() {
        return Err(MobileError::refused(format!(
            "{} is already a YEV project (yev.toml exists); refusing to overwrite it",
            dir.display()
        )));
    }
    let display_name = options.name.trim();
    if display_name.is_empty()
        || display_name.chars().count() > 64
        || display_name.chars().any(|c| c.is_control())
    {
        return Err(MobileError::io(
            "invalid app name (1-64 characters, no control characters)",
        ));
    }
    if !valid_common_id(&options.id) {
        return Err(MobileError::refused(format!(
            "invalid id `{}`: use reverse-DNS like com.example.app (at least two segments, each starting with a letter, letters/digits/underscores only, so it is valid as both applicationId and BundleIdentifier)",
            options.id
        )));
    }
    if options.platforms.is_empty()
        || options
            .platforms
            .iter()
            .any(|p| !matches!(p.as_str(), "android" | "ios"))
    {
        return Err(MobileError::io(
            "platforms must be a comma-separated subset of: android,ios",
        ));
    }
    if !(21..=35).contains(&options.min_android) {
        return Err(MobileError::io("min_android must be an API level 21-35"));
    }
    let package_name = package_name_for(display_name, &options.id);

    let mut permissions: Vec<Permission> = vec![
        Permission {
            name: "internet".to_string(),
            reason: "Sync your data with the service over HTTPS.".to_string(),
        },
        Permission {
            name: "notifications".to_string(),
            reason: "Remind you about updates you asked for; notifications never contain sensitive data."
                .to_string(),
        },
    ];
    for (name, reason) in &options.extra_permissions {
        let name = normalize_permission(name);
        if permission_info(&name).is_none() {
            return Err(MobileError::refused(format!(
                "unknown permission `{name}`; refusing to scaffold an unmapped permission"
            )));
        }
        if reason.trim().is_empty() {
            return Err(MobileError::refused(format!(
                "permission `{name}` needs a reason: --permission {name}=\"why the user benefits\""
            )));
        }
        if let Some(existing) = permissions.iter_mut().find(|p| p.name == name) {
            existing.reason = reason.clone();
        } else {
            permissions.push(Permission {
                name,
                reason: reason.clone(),
            });
        }
    }

    let cfg = MobileConfig {
        package_name: package_name.clone(),
        version: "0.1.0".to_string(),
        entry: "src/main.yev".to_string(),
        display_name: display_name.to_string(),
        id: options.id.clone(),
        application_id: options.id.clone(),
        bundle_id: options.id.clone(),
        platforms: options.platforms.clone(),
        min_android: Some(options.min_android.to_string()),
        target_android: Some("34".to_string()),
        min_ios: Some(options.min_ios.clone()),
        permissions: permissions.clone(),
        data: vec![
            DataDecl {
                name: "account_email".to_string(),
                declaration:
                    "Sign-in and account recovery | linked=yes | shared=no | tracking=no"
                        .to_string(),
            },
            DataDecl {
                name: "app_usage".to_string(),
                declaration:
                    "Understand which features are used so they can be improved | linked=no | shared=no | tracking=no"
                        .to_string(),
            },
        ],
        has_mobile_section: true,
        has_privacy_section: true,
    };

    let platforms_toml = options
        .platforms
        .iter()
        .map(|p| format!("\"{p}\""))
        .collect::<Vec<_>>()
        .join(", ");
    let mut toml = format!(
        "[package]\nname = \"{}\"\nversion = \"0.1.0\"\nentry = \"src/main.yev\"\n\n[dependencies]\n\n[mobile]\nname = \"{}\"\nid = \"{}\"\napplication_id = \"{}\"\nbundle_id = \"{}\"\nplatforms = [{}]\nmin_android = {}\ntarget_android = 34\nmin_ios = \"{}\"\n\n# Every permission needs a user-facing reason. `yevc mobile check`\n# refuses a permission without one, and the platform files are\n# generated from this list only.\n[mobile.permissions]\n",
        toml_escape(&package_name),
        toml_escape(display_name),
        toml_escape(&options.id),
        toml_escape(&options.id),
        toml_escape(&options.id),
        platforms_toml,
        options.min_android,
        toml_escape(&options.min_ios),
    );
    for perm in &permissions {
        toml.push_str(&format!(
            "{} = \"{}\"\n",
            perm.name,
            toml_escape(perm.reason.trim())
        ));
    }
    toml.push_str(
        "\n# Privacy inventory: every data type the app collects, why, and\n# whether it is linked to identity, shared, or used for tracking.\n# Keep this truthful — the privacy report and PrivacyInfo.xcprivacy\n# are generated from it, and the stores hold you to it.\n[mobile.privacy]\n",
    );
    for data in &cfg.data {
        toml.push_str(&format!(
            "{} = \"{}\"\n",
            data.name,
            toml_escape(&data.declaration)
        ));
    }

    let main_yev = format!(
        "// {} — YEV mobile app entry point.\n// Network calls must use https://; secrets belong in a secret\n// store, never in source; notifications must not carry\n// sensitive data. `yevc mobile check` enforces all three.\nfn main() -> Int {{\n    println(\"Hello, {}\");\n    return 0;\n}}\n",
        display_name.replace('\n', " "),
        display_name.replace(['"', '\\', '\n'], " ")
    );

    let mut report = InitReport {
        display_name: display_name.to_string(),
        package_name,
        id: options.id.clone(),
        created: Vec::new(),
        kept: Vec::new(),
    };
    let write_new = |rel: &str, content: &str, report: &mut InitReport| -> MResult<()> {
        let path = dir.join(rel);
        if path.exists() {
            report.kept.push(rel.to_string());
            return Ok(());
        }
        write_file(&path, content)?;
        report.created.push(rel.to_string());
        Ok(())
    };
    write_new("yev.toml", &toml, &mut report)?;
    write_new("src/main.yev", &main_yev, &mut report)?;
    write_new(
        ".gitignore",
        "build/\n*.keystore\n*.jks\n*.p12\n*.mobileprovision\n.env\n",
        &mut report,
    )?;
    if cfg.has_platform("android") {
        write_new(
            "android/AndroidManifest.xml",
            &android_manifest(&cfg),
            &mut report,
        )?;
    }
    if cfg.has_platform("ios") {
        write_new("ios/Info.plist", &ios_info_plist(&cfg), &mut report)?;
        write_new(
            "ios/PrivacyInfo.xcprivacy",
            &ios_privacy_manifest(&cfg),
            &mut report,
        )?;
    }
    Ok(report)
}

// ---------------------------------------------------------------------
// `mobile privacy`
// ---------------------------------------------------------------------

fn bool_json(value: Option<bool>) -> &'static str {
    match value {
        Some(true) => "true",
        Some(false) => "false",
        None => "null",
    }
}

fn bool_text(value: Option<bool>) -> &'static str {
    match value {
        Some(true) => "yes",
        Some(false) => "no",
        None => "unknown (not declared)",
    }
}

pub fn privacy_report(cfg: &MobileConfig) -> MResult<(String, String)> {
    if cfg.data.is_empty() {
        return Err(MobileError::refused(
            "privacy inventory is missing ([mobile.privacy] is empty); refusing to generate a report that claims no data is collected",
        ));
    }
    for perm in dedup_permissions(cfg) {
        if perm.reason.trim().is_empty() {
            return Err(MobileError::refused(format!(
                "permission `{}` has no reason in [mobile.permissions]; the privacy report would be incomplete",
                perm.name
            )));
        }
    }
    let tracking = cfg
        .data
        .iter()
        .any(|d| data_flags(&d.declaration).3 == Some(true));
    let shared = cfg
        .data
        .iter()
        .any(|d| data_flags(&d.declaration).2 == Some(true));

    let mut perm_json = Vec::new();
    let mut perm_text = Vec::new();
    for perm in dedup_permissions(cfg) {
        let info = permission_info(&perm.name);
        let android: Vec<String> = info
            .as_ref()
            .map(|i| i.android.iter().map(|s| s.to_string()).collect())
            .unwrap_or_default();
        let ios_key = info.as_ref().and_then(|i| i.ios_usage_key);
        perm_json.push(format!(
            "{{\"name\":\"{}\",\"reason\":\"{}\",\"android_permissions\":[{}],\"ios_usage_key\":{}}}",
            tools::json_escape(&perm.name),
            tools::json_escape(perm.reason.trim()),
            json_string_list(&android),
            match ios_key {
                Some(key) => format!("\"{key}\""),
                None => "null".to_string(),
            }
        ));
        perm_text.push(format!(
            "- {}: {}\n  Android: {}\n  iOS usage key: {}",
            perm.name,
            perm.reason.trim(),
            if android.is_empty() {
                "none (no single manifest permission)".to_string()
            } else {
                android.join(", ")
            },
            ios_key.unwrap_or("none")
        ));
    }
    let mut data_json = Vec::new();
    let mut data_text = Vec::new();
    for data in &cfg.data {
        let (purpose, linked, data_shared, data_tracking) = data_flags(&data.declaration);
        data_json.push(format!(
            "{{\"type\":\"{}\",\"purpose\":\"{}\",\"linked_to_identity\":{},\"shared\":{},\"used_for_tracking\":{},\"apple_privacy_type\":{}}}",
            tools::json_escape(&data.name),
            tools::json_escape(&purpose),
            bool_json(linked),
            bool_json(data_shared),
            bool_json(data_tracking),
            match apple_data_type(&data.name) {
                Some(t) => format!("\"{t}\""),
                None => "null".to_string(),
            }
        ));
        data_text.push(format!(
            "- {}: {}\n  linked to identity: {}; shared: {}; used for tracking: {}",
            data.name,
            if purpose.is_empty() {
                "(no purpose declared)"
            } else {
                &purpose
            },
            bool_text(linked),
            bool_text(data_shared),
            bool_text(data_tracking)
        ));
    }
    let disclaimer = "Generated from the declarations in yev.toml [mobile] only. It is not a runtime audit, not legal advice, and does not fill in the App Store / Google Play privacy questionnaires for you — verify it against what the app and its SDKs actually collect.";
    let json = format!(
        "{{\"app\":\"{}\",\"id\":\"{}\",\"application_id\":\"{}\",\"bundle_id\":\"{}\",\"platforms\":[{}],\"permissions\":[{}],\"data_collected\":[{}],\"any_data_shared\":{},\"any_tracking\":{},\"source\":\"yev.toml [mobile]\",\"disclaimer\":\"{}\"}}\n",
        tools::json_escape(&cfg.display_name),
        tools::json_escape(&cfg.id),
        tools::json_escape(cfg.app_id()),
        tools::json_escape(cfg.ios_id()),
        json_string_list(&cfg.platforms),
        perm_json.join(","),
        data_json.join(","),
        shared,
        tracking,
        tools::json_escape(disclaimer)
    );
    let text = format!(
        "Privacy report: {} ({})\nPlatforms: {}\n\nPermissions (each with its declared reason):\n{}\n\nData collected (declared in [mobile.privacy]):\n{}\n\nAny data shared: {}\nAny tracking: {}\n\nNote: {disclaimer}\n",
        cfg.display_name,
        cfg.id,
        cfg.platforms.join(", "),
        if perm_text.is_empty() {
            "- none declared".to_string()
        } else {
            perm_text.join("\n")
        },
        data_text.join("\n"),
        if shared { "yes" } else { "no (as declared)" },
        if tracking { "yes" } else { "no (as declared)" },
    );
    Ok((json, text))
}

// ---------------------------------------------------------------------
// `mobile release`: readiness report, never a fake build
// ---------------------------------------------------------------------

fn on_path(program: &str) -> bool {
    let Some(paths) = std::env::var_os("PATH") else {
        return false;
    };
    std::env::split_paths(&paths).any(|dir| dir.join(program).is_file())
}

fn find_files(dir: &Path, extensions: &[&str], depth: usize, out: &mut Vec<PathBuf>) {
    if depth == 0 {
        return;
    }
    let Ok(entries) = std::fs::read_dir(dir) else {
        return;
    };
    let mut paths: Vec<PathBuf> = entries.filter_map(|e| e.ok().map(|e| e.path())).collect();
    paths.sort();
    for path in paths {
        if path.is_dir() {
            let name = path
                .file_name()
                .map(|n| n.to_string_lossy().to_string())
                .unwrap_or_default();
            if !matches!(name.as_str(), ".git" | "target") {
                find_files(&path, extensions, depth - 1, out);
            }
        } else if extensions.iter().any(|ext| {
            path.file_name()
                .map(|n| n.to_string_lossy().to_lowercase().ends_with(ext))
                .unwrap_or(false)
        }) {
            out.push(path);
        }
    }
}

fn rel_list(dir: &Path, files: &[PathBuf]) -> Vec<String> {
    files
        .iter()
        .map(|f| {
            f.strip_prefix(dir)
                .unwrap_or(f)
                .to_string_lossy()
                .replace('\\', "/")
        })
        .collect()
}

#[derive(Default)]
struct ArtifactReport {
    name: &'static str,
    present: Vec<String>,
    missing: Vec<String>,
}

impl ArtifactReport {
    fn ready(&self) -> bool {
        self.missing.is_empty()
    }
    fn json(&self) -> String {
        format!(
            "{{\"artifact\":\"{}\",\"ready\":{},\"present\":[{}],\"missing\":[{}]}}",
            self.name,
            self.ready(),
            json_string_list(&self.present),
            json_string_list(&self.missing)
        )
    }
    fn text(&self) -> String {
        let mut out = format!(
            "{}: {}\n",
            self.name,
            if self.ready() { "ready" } else { "NOT ready" }
        );
        for item in &self.present {
            out.push_str(&format!("  present: {item}\n"));
        }
        for item in &self.missing {
            out.push_str(&format!("  missing: {item}\n"));
        }
        out
    }
}

pub struct ReleaseReport {
    pub ready: bool,
    pub json: String,
    pub text: String,
    pub sbom_path: Option<String>,
}

pub fn release_report(dir: &Path, cfg: &MobileConfig, version: &str) -> ReleaseReport {
    let findings = check_project(dir, cfg);
    let check_errors: Vec<&Finding> = findings.iter().filter(|f| f.severity == "error").collect();
    let check_warnings = findings.iter().filter(|f| f.severity == "warning").count();

    let mut artifacts: Vec<ArtifactReport> = Vec::new();

    if cfg.has_platform("android") {
        // Shared Android prerequisites.
        let mut present = Vec::new();
        let mut missing = Vec::new();
        if dir.join("android/AndroidManifest.xml").is_file() {
            present.push("android/AndroidManifest.xml".to_string());
        } else {
            missing
                .push("android/AndroidManifest.xml (run `yevc mobile android <dir>`)".to_string());
        }
        if valid_android_id(cfg.app_id()) {
            present.push(format!("applicationId {}", cfg.app_id()));
        } else {
            missing.push(format!(
                "valid applicationId (currently `{}`)",
                cfg.app_id()
            ));
        }
        // Signing: a release keystore that is not the debug one.
        let mut keystores = Vec::new();
        find_files(dir, &[".keystore", ".jks"], 3, &mut keystores);
        let release_keys: Vec<&PathBuf> = keystores
            .iter()
            .filter(|p| {
                !p.file_name()
                    .map(|n| n.to_string_lossy().to_lowercase().contains("debug"))
                    .unwrap_or(false)
            })
            .collect();
        let env_key = std::env::var("YEV_ANDROID_KEYSTORE")
            .or_else(|_| std::env::var("ANDROID_KEYSTORE"))
            .ok()
            .filter(|p| Path::new(p).is_file());
        if let Some(key) = env_key {
            present.push(format!("release signing keystore (env): {key}"));
        } else if !release_keys.is_empty() {
            present.push(format!(
                "release signing keystore: {}",
                rel_list(
                    dir,
                    &release_keys
                        .iter()
                        .map(|p| (*p).clone())
                        .collect::<Vec<_>>()
                )
                .join(", ")
            ));
        } else if !keystores.is_empty() {
            missing.push(
                "release signing keystore (only a debug keystore was found; a debug-signed build cannot be published — create your own release key and keep it backed up, losing it means losing the app identity)"
                    .to_string(),
            );
        } else {
            missing.push(
                "release signing keystore (none found; create your own release key, e.g. with keytool, and keep it backed up outside the repo)"
                    .to_string(),
            );
        }
        // Toolchain.
        let sdk_env = std::env::var("ANDROID_HOME")
            .or_else(|_| std::env::var("ANDROID_SDK_ROOT"))
            .ok()
            .filter(|p| Path::new(p).is_dir());
        let home_sdk = std::env::var("HOME")
            .map(|h| PathBuf::from(h).join("Android/sdk"))
            .ok()
            .filter(|p| p.is_dir());
        if let Some(sdk) = sdk_env {
            present.push(format!("Android SDK: {sdk}"));
        } else if let Some(sdk) = home_sdk {
            present.push(format!("Android SDK: {}", sdk.display()));
        } else if on_path("aapt2") || on_path("apksigner") {
            present.push("Android build tools on PATH".to_string());
        } else {
            missing.push(
                "Android SDK/NDK (ANDROID_HOME unset and no ~/Android/sdk; needed to build and sign)"
                    .to_string(),
            );
        }
        // Built artifacts.
        let mut apks = Vec::new();
        find_files(dir, &[".apk"], 5, &mut apks);
        let mut aabs = Vec::new();
        find_files(dir, &[".aab"], 5, &mut aabs);

        let mut apk = ArtifactReport {
            name: "Android APK",
            present: present.clone(),
            missing: missing.clone(),
        };
        if apks.is_empty() {
            apk.missing.push(
                "built APK (yevc does not build one here; the YEV repo's scripts/build_android.py builds a signed APK from a .yev file given the Android SDK/NDK and your release keystore)"
                    .to_string(),
            );
        } else {
            apk.present
                .push(format!("built APK: {}", rel_list(dir, &apks).join(", ")));
        }
        artifacts.push(apk);

        let mut aab = ArtifactReport {
            name: "Android AAB (Google Play)",
            present,
            missing,
        };
        if aabs.is_empty() {
            aab.missing.push(
                "built AAB (no AAB bundler in YEV tooling yet; Google Play requires an AAB, so Play release is not possible from yevc alone today)"
                    .to_string(),
            );
        } else {
            aab.present
                .push(format!("built AAB: {}", rel_list(dir, &aabs).join(", ")));
        }
        aab.missing.push(
            "Google Play developer account (cannot be verified locally; needed to publish)"
                .to_string(),
        );
        artifacts.push(aab);
    }

    if cfg.has_platform("ios") {
        let mut present = Vec::new();
        let mut missing = Vec::new();
        if dir.join("ios/Info.plist").is_file() {
            present.push("ios/Info.plist".to_string());
        } else {
            missing.push("ios/Info.plist (run `yevc mobile ios <dir>`)".to_string());
        }
        if dir.join("ios/PrivacyInfo.xcprivacy").is_file() {
            present.push("ios/PrivacyInfo.xcprivacy".to_string());
        } else {
            missing.push("ios/PrivacyInfo.xcprivacy (run `yevc mobile ios <dir>`)".to_string());
        }
        if valid_ios_id(cfg.ios_id()) {
            present.push(format!("BundleIdentifier {}", cfg.ios_id()));
        } else {
            missing.push(format!(
                "valid BundleIdentifier (currently `{}`)",
                cfg.ios_id()
            ));
        }
        if std::env::consts::OS == "macos" {
            present.push("macOS host".to_string());
            if on_path("xcodebuild") {
                present.push("Xcode (xcodebuild on PATH)".to_string());
            } else {
                missing.push("Xcode (xcodebuild not on PATH)".to_string());
            }
        } else {
            missing.push(format!(
                "macOS + Xcode (this host is {}; iOS archives/IPAs can only be built and signed on macOS with Xcode — no tool on this machine can produce one)",
                std::env::consts::OS
            ));
        }
        let mut profiles = Vec::new();
        find_files(dir, &[".mobileprovision", ".p12"], 3, &mut profiles);
        if profiles.is_empty() {
            missing.push(
                "signing certificate + provisioning profile (none found in the project)"
                    .to_string(),
            );
        } else {
            present.push(format!(
                "signing material: {}",
                rel_list(dir, &profiles).join(", ")
            ));
        }
        missing.push(
            "Apple Developer account (cannot be verified locally; needed for signing, TestFlight and the App Store)"
                .to_string(),
        );
        let mut archives = Vec::new();
        find_files(dir, &[".ipa"], 5, &mut archives);
        let mut archive = ArtifactReport {
            name: "iOS archive",
            present: present.clone(),
            missing: missing.clone(),
        };
        archive.missing.push(
            "built .xcarchive (yevc has no iOS bundler; archive with Xcode on macOS)".to_string(),
        );
        artifacts.push(archive);
        let mut ipa = ArtifactReport {
            name: "iOS IPA",
            present,
            missing,
        };
        if archives.is_empty() {
            ipa.missing.push(
                "built IPA (export from the Xcode archive on macOS; cannot be produced here)"
                    .to_string(),
            );
        } else {
            ipa.present.push(format!(
                "built IPA: {}",
                rel_list(dir, &archives).join(", ")
            ));
        }
        artifacts.push(ipa);
    }

    // SBOM via the existing generator, when dependencies resolve.
    let sbom_dir = dir.join("mobile");
    let sbom_file = sbom_dir.join("sbom.cyclonedx.json");
    let (sbom_path, sbom_note) = match tools::read_manifest(dir) {
        Ok(manifest) => {
            let extra = vec![dir.join("yev-registry")];
            match tools::resolve_dependency_graph_scoped(
                &manifest,
                dir,
                &extra,
                tools::GraphOptions::pinned(),
            ) {
                Ok(graph) => match tools::sbom_components_scoped(&manifest, dir, &graph) {
                    Ok((root, components)) => {
                        let text = tools::sbom_cyclonedx(&root, &components, version);
                        match write_file(&sbom_file, &text) {
                            Ok(()) => (
                                Some("mobile/sbom.cyclonedx.json".to_string()),
                                format!(
                                    "SBOM (CycloneDX, {} dependencies) written to mobile/sbom.cyclonedx.json",
                                    components.len()
                                ),
                            ),
                            Err(e) => (None, format!("SBOM could not be written: {}", e.message)),
                        }
                    }
                    Err(e) => (None, format!("SBOM could not be generated: {e}")),
                },
                Err(e) => (
                    None,
                    format!("SBOM not generated: dependencies do not resolve ({e})"),
                ),
            }
        }
        Err(e) => (None, format!("SBOM not generated: {e}")),
    };

    let ready =
        check_errors.is_empty() && !artifacts.is_empty() && artifacts.iter().all(|a| a.ready());
    let findings_json: Vec<String> = findings
        .iter()
        .map(|f| {
            format!(
                "{{\"severity\":\"{}\",\"code\":\"{}\",\"message\":\"{}\"}}",
                f.severity,
                f.code,
                tools::json_escape(&f.message)
            )
        })
        .collect();
    let json = format!(
        "{{\"app\":\"{}\",\"id\":\"{}\",\"platforms\":[{}],\"ready\":{},\"check_errors\":{},\"check_warnings\":{},\"findings\":[{}],\"artifacts\":[{}],\"sbom\":{},\"sbom_note\":\"{}\",\"note\":\"Readiness report only: yevc mobile release does not build, sign or upload anything.\"}}\n",
        tools::json_escape(&cfg.display_name),
        tools::json_escape(&cfg.id),
        json_string_list(&cfg.platforms),
        ready,
        check_errors.len(),
        check_warnings,
        findings_json.join(","),
        artifacts
            .iter()
            .map(|a| a.json())
            .collect::<Vec<_>>()
            .join(","),
        match &sbom_path {
            Some(p) => format!("\"{p}\""),
            None => "null".to_string(),
        },
        tools::json_escape(&sbom_note)
    );
    let mut text = format!(
        "Mobile release readiness: {} ({})\nPlatforms: {}\nOverall: {}\n`yevc mobile check`: {} errors, {} warnings\n",
        cfg.display_name,
        cfg.id,
        cfg.platforms.join(", "),
        if ready {
            "ready"
        } else {
            "NOT ready (see missing items below)"
        },
        check_errors.len(),
        check_warnings
    );
    for finding in &findings {
        text.push_str(&format!(
            "  [{}] {}: {}\n",
            finding.severity, finding.code, finding.message
        ));
    }
    text.push('\n');
    for artifact in &artifacts {
        text.push_str(&artifact.text());
    }
    text.push_str(&format!(
        "\n{sbom_note}\nNote: readiness report only — yevc mobile release does not build, sign or upload anything.\n"
    ));
    ReleaseReport {
        ready,
        json,
        text,
        sbom_path,
    }
}

// ---------------------------------------------------------------------
// CLI: `yevc mobile <init|check|privacy|release|android|ios> ...`
// Exit codes follow the rest of yevc: 0 ok, 1 check/refusal,
// 2 usage or I/O.
// ---------------------------------------------------------------------

fn mobile_usage() -> &'static str {
    "usage:\n\
     \x20 yevc mobile init <dir> --name <app name> --id <com.example.app> [--platforms android,ios] [--min-android 24] [--min-ios 15.0] [--permission camera=\"reason\"]\n\
     \x20 yevc mobile check <dir> [--json]\n\
     \x20 yevc mobile privacy <dir> [--json] [--out <dir>]\n\
     \x20 yevc mobile release <dir> [--json] [--out <dir>]\n\
     \x20 yevc mobile android <dir>\n\
     \x20 yevc mobile ios <dir>\n"
}

fn usage_error(msg: &str) -> ExitCode {
    eprintln!("yevc: {msg}");
    eprint!("{}", mobile_usage());
    ExitCode::from(2)
}

fn mobile_exit<T>(result: MResult<T>) -> Result<T, ExitCode> {
    result.map_err(|e| {
        eprintln!("yevc: {}", e.message);
        ExitCode::from(e.code)
    })
}

struct DirArgs {
    dir: String,
    json: bool,
    out: Option<String>,
}

fn parse_dir_args(cmd: &str, args: &[String], allow_out: bool) -> Result<DirArgs, ExitCode> {
    let mut dir: Option<String> = None;
    let mut json = false;
    let mut out: Option<String> = None;
    let mut i = 0;
    while i < args.len() {
        match args[i].as_str() {
            "--json" => {
                json = true;
                i += 1;
            }
            "--out" | "-o" if allow_out => match args.get(i + 1) {
                Some(v) => {
                    out = Some(v.clone());
                    i += 2;
                }
                None => {
                    return Err(usage_error(&format!(
                        "`mobile {cmd} --out` needs a directory"
                    )))
                }
            },
            other if other.starts_with("--out=") && allow_out => {
                out = Some(other["--out=".len()..].to_string());
                i += 1;
            }
            other if other.starts_with('-') => {
                return Err(usage_error(&format!(
                    "unknown flag `{other}` for `mobile {cmd}`"
                )));
            }
            other => {
                if dir.is_some() {
                    return Err(usage_error(&format!(
                        "`mobile {cmd}` takes exactly one project directory"
                    )));
                }
                dir = Some(other.to_string());
                i += 1;
            }
        }
    }
    match dir {
        Some(dir) => Ok(DirArgs { dir, json, out }),
        None => Err(usage_error(&format!(
            "`mobile {cmd}` takes a project directory"
        ))),
    }
}

fn cmd_mobile_init(args: &[String]) -> ExitCode {
    let mut dir: Option<String> = None;
    let mut name: Option<String> = None;
    let mut id: Option<String> = None;
    let mut platforms: Vec<String> = vec!["android".to_string(), "ios".to_string()];
    let mut min_android: u32 = 24;
    let mut min_ios = "15.0".to_string();
    let mut extra_permissions: Vec<(String, String)> = Vec::new();
    let mut i = 0;
    while i < args.len() {
        let arg = args[i].as_str();
        let (flag, inline_value) = match arg.split_once('=') {
            Some((f, v)) if f.starts_with("--") => (f, Some(v.to_string())),
            _ => (arg, None),
        };
        let take_value = |i: &mut usize| -> Option<String> {
            if let Some(v) = &inline_value {
                *i += 1;
                Some(v.clone())
            } else {
                match args.get(*i + 1) {
                    Some(v) => {
                        let v = v.clone();
                        *i += 2;
                        Some(v)
                    }
                    None => None,
                }
            }
        };
        match flag {
            "--name" => match take_value(&mut i) {
                Some(v) => name = Some(v),
                None => return usage_error("`mobile init --name` needs an app name"),
            },
            "--id" | "--application-id" | "--bundle-id" => match take_value(&mut i) {
                Some(v) => id = Some(v),
                None => return usage_error("`mobile init --id` needs an id like com.example.app"),
            },
            "--platforms" => match take_value(&mut i) {
                Some(v) => {
                    platforms = v
                        .split(',')
                        .map(|p| p.trim().to_lowercase())
                        .filter(|p| !p.is_empty())
                        .collect()
                }
                None => return usage_error("`mobile init --platforms` needs android,ios"),
            },
            "--min-android" => match take_value(&mut i) {
                Some(v) => match v.trim().parse::<u32>() {
                    Ok(n) => min_android = n,
                    Err(_) => {
                        return usage_error("`mobile init --min-android` needs an API level like 24")
                    }
                },
                None => return usage_error("`mobile init --min-android` needs an API level"),
            },
            "--min-ios" => match take_value(&mut i) {
                Some(v) => min_ios = v,
                None => return usage_error("`mobile init --min-ios` needs a version like 15.0"),
            },
            "--permission" => match take_value(&mut i) {
                Some(v) => match v.split_once('=') {
                    Some((perm, reason)) => {
                        extra_permissions.push((perm.to_string(), reason.to_string()))
                    }
                    None => {
                        return usage_error(
                            "`mobile init --permission` needs name=\"reason\", e.g. --permission camera=\"Scan QR codes you point at\"",
                        )
                    }
                },
                None => return usage_error("`mobile init --permission` needs name=\"reason\""),
            },
            other if other.starts_with('-') => {
                return usage_error(&format!("unknown flag `{other}` for `mobile init`"));
            }
            other => {
                if dir.is_some() {
                    return usage_error("`mobile init` takes exactly one directory");
                }
                dir = Some(other.to_string());
                i += 1;
            }
        }
    }
    let Some(dir) = dir else {
        return usage_error("`mobile init` takes a directory");
    };
    let Some(id) = id else {
        return usage_error(
            "`mobile init` needs --id <com.example.app> (your own reverse-DNS id; it becomes the applicationId and BundleIdentifier)",
        );
    };
    let name = name.unwrap_or_else(|| {
        Path::new(&dir)
            .file_name()
            .map(|n| n.to_string_lossy().to_string())
            .unwrap_or_else(|| "app".to_string())
    });
    let options = InitOptions {
        name,
        id,
        platforms,
        min_android,
        min_ios,
        extra_permissions,
    };
    match mobile_exit(init_mobile(Path::new(&dir), &options)) {
        Ok(report) => {
            println!(
                "initialized mobile project {} ({}) in {dir}",
                report.display_name, report.id
            );
            for rel in &report.created {
                println!("  created {rel}");
            }
            for rel in &report.kept {
                println!("  kept existing {rel}");
            }
            println!("next: yevc mobile check {dir}");
            ExitCode::SUCCESS
        }
        Err(code) => code,
    }
}

fn cmd_mobile_check(args: &[String]) -> ExitCode {
    let parsed = match parse_dir_args("check", args, false) {
        Ok(p) => p,
        Err(code) => return code,
    };
    let dir = Path::new(&parsed.dir);
    let cfg = match mobile_exit(load_config(dir)) {
        Ok(cfg) => cfg,
        Err(code) => return code,
    };
    let findings = check_project(dir, &cfg);
    let errors = findings.iter().filter(|f| f.severity == "error").count();
    let warnings = findings.iter().filter(|f| f.severity == "warning").count();
    if parsed.json {
        let items: Vec<String> = findings
            .iter()
            .map(|f| {
                format!(
                    "{{\"severity\":\"{}\",\"code\":\"{}\",\"message\":\"{}\"}}",
                    f.severity,
                    f.code,
                    tools::json_escape(&f.message)
                )
            })
            .collect();
        println!(
            "{{\"app\":\"{}\",\"id\":\"{}\",\"errors\":{errors},\"warnings\":{warnings},\"findings\":[{}]}}",
            tools::json_escape(&cfg.display_name),
            tools::json_escape(&cfg.id),
            items.join(",")
        );
    } else {
        println!(
            "mobile check {} ({}) in {}",
            cfg.display_name, cfg.id, parsed.dir
        );
        for finding in &findings {
            println!(
                "[{}] {}: {}",
                finding.severity, finding.code, finding.message
            );
        }
        println!("mobile check: {errors} errors, {warnings} warnings");
    }
    if errors == 0 {
        ExitCode::SUCCESS
    } else {
        ExitCode::from(1)
    }
}

fn cmd_mobile_privacy(args: &[String]) -> ExitCode {
    let parsed = match parse_dir_args("privacy", args, true) {
        Ok(p) => p,
        Err(code) => return code,
    };
    let dir = Path::new(&parsed.dir);
    let cfg = match mobile_exit(load_config(dir)) {
        Ok(cfg) => cfg,
        Err(code) => return code,
    };
    let (json, text) = match mobile_exit(privacy_report(&cfg)) {
        Ok(v) => v,
        Err(code) => return code,
    };
    let out_dir = parsed
        .out
        .as_deref()
        .map(PathBuf::from)
        .unwrap_or_else(|| dir.join("mobile"));
    if let Err(code) = mobile_exit(
        write_file(&out_dir.join("privacy.json"), &json)
            .and_then(|()| write_file(&out_dir.join("privacy.txt"), &text)),
    ) {
        return code;
    }
    if parsed.json {
        print!("{json}");
    } else {
        print!("{text}");
    }
    println!(
        "privacy report written to {} and {}",
        out_dir.join("privacy.json").display(),
        out_dir.join("privacy.txt").display()
    );
    ExitCode::SUCCESS
}

fn cmd_mobile_release(args: &[String], version: &str) -> ExitCode {
    let parsed = match parse_dir_args("release", args, true) {
        Ok(p) => p,
        Err(code) => return code,
    };
    let dir = Path::new(&parsed.dir);
    let cfg = match mobile_exit(load_config(dir)) {
        Ok(cfg) => cfg,
        Err(code) => return code,
    };
    let report = release_report(dir, &cfg, version);
    let out_dir = parsed
        .out
        .as_deref()
        .map(PathBuf::from)
        .unwrap_or_else(|| dir.join("mobile"));
    if let Err(code) = mobile_exit(
        write_file(&out_dir.join("release.json"), &report.json)
            .and_then(|()| write_file(&out_dir.join("release.txt"), &report.text)),
    ) {
        return code;
    }
    if parsed.json {
        print!("{}", report.json);
    } else {
        print!("{}", report.text);
    }
    println!(
        "release report written to {} and {}",
        out_dir.join("release.json").display(),
        out_dir.join("release.txt").display()
    );
    if report.ready {
        ExitCode::SUCCESS
    } else {
        ExitCode::from(1)
    }
}

fn cmd_mobile_generate(cmd: &str, args: &[String]) -> ExitCode {
    let parsed = match parse_dir_args(cmd, args, false) {
        Ok(p) => p,
        Err(code) => return code,
    };
    if parsed.json {
        return usage_error(&format!("`mobile {cmd}` does not take --json"));
    }
    let dir = Path::new(&parsed.dir);
    let cfg = match mobile_exit(load_config(dir)) {
        Ok(cfg) => cfg,
        Err(code) => return code,
    };
    let result = if cmd == "android" {
        generate_android(dir, &cfg)
    } else {
        generate_ios(dir, &cfg)
    };
    match mobile_exit(result) {
        Ok(files) => {
            for rel in &files {
                println!("generated {rel} from yev.toml [mobile]");
            }
            ExitCode::SUCCESS
        }
        Err(code) => code,
    }
}

pub fn cmd_mobile(args: &[String], version: &str) -> ExitCode {
    let Some(sub) = args.first().map(|s| s.as_str()) else {
        return usage_error(
            "`mobile` needs a subcommand: init, check, privacy, release, android or ios",
        );
    };
    let rest = &args[1..];
    match sub {
        "init" => cmd_mobile_init(rest),
        "check" => cmd_mobile_check(rest),
        "privacy" => cmd_mobile_privacy(rest),
        "release" => cmd_mobile_release(rest, version),
        "android" | "ios" => cmd_mobile_generate(sub, rest),
        other => usage_error(&format!(
            "unknown mobile subcommand `{other}` (init, check, privacy, release, android, ios)"
        )),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn ids_must_satisfy_both_stores() {
        assert!(valid_common_id("com.example.app"));
        assert!(!valid_common_id("app"));
        assert!(!valid_common_id("com.example.my-app")); // hyphen: bad applicationId
        assert!(!valid_common_id("com.example.my_app")); // underscore: bad bundle id
        assert!(!valid_common_id("com.1example.app"));
        assert!(valid_android_id("com.example.my_app"));
        assert!(valid_ios_id("com.example.my-app"));
    }

    #[test]
    fn parses_mobile_sections_and_array_permissions() {
        let cfg = parse_mobile_config(
            "[package]\nname = \"x\"\n\n[mobile]\nid = \"com.example.x\"\nplatforms = [\"android\", \"ios\"]\nmin_android = 26\npermissions = [\"camera\"]\n\n[mobile.permissions]\nnotifications = \"Remind you about orders you placed.\"\n\n[mobile.privacy]\naccount_email = \"Sign-in | linked=yes | shared=no | tracking=no\"\n",
        )
        .unwrap();
        assert!(cfg.has_mobile_section && cfg.has_privacy_section);
        assert_eq!(cfg.min_android_sdk(), 26);
        // Array-declared camera has no reason yet; check must flag it.
        let camera = cfg.permissions.iter().find(|p| p.name == "camera").unwrap();
        assert!(camera.reason.is_empty());
        assert_eq!(cfg.data.len(), 1);
    }

    #[test]
    fn secret_detection_never_echoes_and_allows_env() {
        assert!(secret_kind("let api_key = \"sk_live_1234567890abcdef\";").is_some());
        assert!(secret_kind("let password = env(\"APP_PASSWORD\");").is_none());
        assert!(secret_kind("let api_key = \"your_api_key_here\";").is_none());
        assert!(secret_kind("println(\"hello\");").is_none());
    }

    #[test]
    fn cleartext_and_notification_checks() {
        assert_eq!(
            cleartext_hosts("get(\"http://api.insecure.test/v1\")"),
            vec!["api.insecure.test".to_string()]
        );
        assert!(cleartext_hosts("get(\"http://localhost:8080/\")").is_empty());
        assert!(cleartext_hosts("get(\"https://api.example.com/\")").is_empty());
        assert!(sensitive_notification(
            "notify_user(\"Your OTP is \" + code);"
        ));
        assert!(!sensitive_notification("notify_user(\"Order shipped\");"));
    }
}
