//! `yevc mobile`: mobile project scaffolding, static checks and
//! the Android build.
//!
//! Scope, honestly: this module generates and validates the
//! declarative mobile layer of a YEV project — the `[mobile]`
//! section of `yev.toml`, `android/AndroidManifest.xml`,
//! `ios/Info.plist`, `ios/PrivacyInfo.xcprivacy`, a privacy report
//! and a release-readiness report (with an SBOM from the existing
//! `tools` SBOM generator) — and, since closure batch 36,
//! `yevc mobile build` builds a signed APK (and, when bundletool
//! is present, a signed AAB) itself: it ports the proven
//! `scripts/build_android_app.py` pipeline (emit-asm per ABI, NDK
//! clang, javac + d8, aapt2, zipalign, apksigner, bundletool)
//! into yevc, with SDK/NDK/JDK discovery and named errors for
//! whatever is missing. The Android bridge (C adapter + Java
//! shim + icon/resources) is a general template generated from
//! the declared name/package/icon/permissions only — the proven
//! Tasks-app bridge/shim sources are embedded in yevc and
//! re-parameterised per project, never hardcoded to
//! `com.yev.tasks`. iOS archives still require macOS + Xcode +
//! an Apple Developer account; `mobile release` reports exactly
//! those gaps instead of pretending otherwise.
//!
//! The checks are static and declaration-based: they scan the
//! manifest declarations and the `.yev` sources for cleartext HTTP,
//! embedded secrets, sensitive data in notifications, permissions
//! without a stated reason, and a missing privacy inventory. They
//! cannot prove what the app does at runtime, and the privacy
//! report is only as truthful as the declarations in `yev.toml`.

use std::collections::BTreeSet;
use std::path::{Path, PathBuf};
use std::process::{Command, ExitCode, Stdio};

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
    /// `[mobile] icon = "assets/icon.png"`: launcher icon PNG,
    /// relative to the project. Empty = generated vector icon.
    pub icon: String,
    /// `[mobile] icon_color = "#RRGGBB"`: generated-icon colour.
    /// Empty = derived deterministically from the app name.
    pub icon_color: String,
    /// `[mobile] icon_color2 = "#RRGGBB"`: second identity
    /// colour for the generated launcher icon gradient/motif.
    pub icon_color2: String,
    /// `[mobile] icon_style = "pulse|cart|sun|coin|book|
    /// heart|media|star|leaf|wave|awning"`: launcher motif.
    /// Empty = derived from the app identity/name.
    pub icon_style: String,
    pub permissions: Vec<Permission>,
    /// closure68-d: normalized permission names declared
    /// with a reason more than once (aliases included:
    /// "mic" + "microphone"). Parsing merges them and
    /// the later reason wins; check names the duplicate
    /// instead of letting one reason silently vanish.
    pub duplicate_permissions: Vec<String>,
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
        "heart_rate" | "body_sensor" => "body_sensors".to_string(),
        "step_counter" | "activity" => "activity_recognition".to_string(),
        "network" => "internet".to_string(),
        "haptics" | "vibrate" => "vibration".to_string(),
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
            // closure54-d: READ_MEDIA_IMAGES exists only
            // from API 33; below that the grant is
            // READ_EXTERNAL_STORAGE (maxSdk-capped).
            android: &[
                "android.permission.READ_MEDIA_IMAGES",
                "android.permission.READ_EXTERNAL_STORAGE",
            ],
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
            // closure54-d: only CONNECT was declared, but
            // the hardware session checks BLUETOOTH_SCAN
            // (API 31+) before scanning and pre-31 scanning
            // needs BLUETOOTH_ADMIN: a declared "bluetooth"
            // app could never scan. Legacy pair is capped
            // with maxSdkVersion in the manifest writer.
            // closure62-d: ADVERTISE was still missing --
            // yev_hs_permission checks it for the
            // advertise variant (API 31+), so a declared
            // "bluetooth" app could never advertise.
            android: &[
                "android.permission.BLUETOOTH_SCAN",
                "android.permission.BLUETOOTH_CONNECT",
                "android.permission.BLUETOOTH_ADVERTISE",
                "android.permission.BLUETOOTH",
                "android.permission.BLUETOOTH_ADMIN",
            ],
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
            // closure54-d: USE_FINGERPRINT is the pre-28
            // grant (maxSdk-capped in the manifest).
            android: &[
                "android.permission.USE_BIOMETRIC",
                "android.permission.USE_FINGERPRINT",
            ],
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
        "vibration" => PermissionInfo {
            // Normal (install-time) permission; haptic patterns
            // are silently dropped by the OS without it.
            android: &["android.permission.VIBRATE"],
            ios_usage_key: None,
            implied_data: None,
            dangerous: false,
        },
        // closure61-d: the bridge's permission-gated
        // sensors (heart rate / step counter,
        // yev_sens_permission) check BODY_SENSORS /
        // ACTIVITY_RECOGNITION, but the permission table
        // had no way to declare either -- an app using
        // them could never be granted, and declaring
        // "body_sensors" was refused as unknown.
        "body_sensors" => PermissionInfo {
            android: &["android.permission.BODY_SENSORS"],
            ios_usage_key: Some("NSMotionUsageDescription"),
            implied_data: Some("health"),
            dangerous: false,
        },
        "activity_recognition" => PermissionInfo {
            // Runtime permission from API 29; unknown
            // (ignored) below that, where step counting
            // needs no grant.
            android: &["android.permission.ACTIVITY_RECOGNITION"],
            ios_usage_key: Some("NSMotionUsageDescription"),
            implied_data: Some("health"),
            dangerous: false,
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

/// Java reserved words (JLS keywords + the literals
/// true/false/null): none can be a package segment.
/// closure67-d: valid_android_id accepted e.g.
/// com.example.class, and generation then emitted
/// `package com.example.class;` into every shim file
/// -- javac rejects it ("<identifier> expected"), so
/// a declared-valid id produced an unbuildable app
/// with the failure surfacing far from its cause.
/// Contextual keywords (var/record/yield/sealed/
/// permits) are legal identifiers and stay allowed.
const JAVA_RESERVED_SEGMENTS: &[&str] = &[
    "abstract",
    "assert",
    "boolean",
    "break",
    "byte",
    "case",
    "catch",
    "char",
    "class",
    "const",
    "continue",
    "default",
    "do",
    "double",
    "else",
    "enum",
    "extends",
    "final",
    "finally",
    "float",
    "for",
    "goto",
    "if",
    "implements",
    "import",
    "instanceof",
    "int",
    "interface",
    "long",
    "native",
    "new",
    "package",
    "private",
    "protected",
    "public",
    "return",
    "short",
    "static",
    "strictfp",
    "super",
    "switch",
    "synchronized",
    "this",
    "throw",
    "throws",
    "transient",
    "try",
    "void",
    "volatile",
    "while",
    "true",
    "false",
    "null",
];

/// Android `applicationId`: at least two dot-separated segments,
/// each starting with a letter, then letters/digits/underscores,
/// and no segment a Java reserved word (the id is also the
/// generated shim's Java package).
pub fn valid_android_id(id: &str) -> bool {
    let segments: Vec<&str> = id.split('.').collect();
    segments.len() >= 2
        && id.len() <= 255
        && segments.iter().all(|seg| {
            !seg.is_empty()
                && seg.chars().next().is_some_and(|c| c.is_ascii_alphabetic())
                && seg.chars().all(|c| c.is_ascii_alphanumeric() || c == '_')
                && !JAVA_RESERVED_SEGMENTS.contains(seg)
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

/// Decode one TOML basic-string escape (the char after
/// the backslash is consumed here). closure62-d: only
/// \n \t \r were decoded, so a hand-written
/// name = "\u0645\u0647\u0627\u0645\u064a" generated an
/// app literally named "u0645u0647..." and \b/\f lost
/// their backslash. Invalid escapes keep the escaped
/// char (the previous lenient behaviour); a malformed
/// \u keeps the 'u' rather than inventing a character.
fn toml_escape_char(chars: &mut std::str::Chars<'_>) -> char {
    match chars.next() {
        Some('n') => '\n',
        Some('t') => '\t',
        Some('r') => '\r',
        Some('b') => '\u{0008}',
        Some('f') => '\u{000c}',
        Some(kind @ ('u' | 'U')) => {
            let digits = if kind == 'u' { 4 } else { 8 };
            let mut value: u32 = 0;
            let mut read = 0;
            for _ in 0..digits {
                match chars.clone().next().and_then(|c| c.to_digit(16)) {
                    Some(d) => {
                        value = value * 16 + d;
                        read += 1;
                        chars.next();
                    }
                    None => break,
                }
            }
            if read == digits {
                char::from_u32(value).unwrap_or(kind)
            } else {
                kind
            }
        }
        Some(other) => other,
        None => '\\',
    }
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
                out.push(toml_escape_char(&mut chars));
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
    let mut chars = inner.chars();
    while let Some(c) = chars.next() {
        if c == '"' || c == '\'' {
            let quote = c;
            let mut item = String::new();
            while let Some(c) = chars.next() {
                if c == '\\' && quote == '"' {
                    // closure62-d: same escape decoding
                    // as toml_string (\uXXXX included).
                    item.push(toml_escape_char(&mut chars));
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
            // closure68-d: a second reasoned declaration
            // (alias or repeat) overwrote the first
            // reason silently; record it for check. The
            // array-form + table-form merge (empty reason
            // first) is the intended path, not a dup.
            if !existing.reason.trim().is_empty() && !cfg.duplicate_permissions.contains(&name) {
                cfg.duplicate_permissions.push(name.clone());
            }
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
                "icon" => cfg.icon = toml_string(v),
                "icon_color" | "iconColor" => cfg.icon_color = toml_string(v),
                "icon_color2" | "iconColor2" | "accent2" => cfg.icon_color2 = toml_string(v),
                "icon_style" | "iconStyle" => cfg.icon_style = toml_string(v),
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
            // closure57-d: U+FFFE/U+FFFF are not valid XML
            // 1.0 characters at all; a display name or
            // permission reason carrying one (hand-edited
            // yev.toml) made aapt2 reject the generated
            // manifest/strings outright. Drop them like
            // the other unrepresentable controls.
            '\u{fffe}' | '\u{ffff}' => {}
            c => out.push(c),
        }
    }
    out
}

/// Value for an Android `<string>` resource (closure55-d).
/// A plain xml_escape was not enough for the app name:
/// aapt2 read a leading `@string/...` / `?attr/...` as a
/// resource reference (link failure, or silently another
/// string as the app name), trimmed leading/trailing
/// spaces, and rejected `%`-substitutions in a name like
/// "50% off %s sale" at compile time. Quote the value
/// when it could be misread (double-quoted string
/// resources are literal and keep their spaces) and let
/// the caller set formatted="false".
fn android_string_value(s: &str) -> String {
    // closure56-d: an apostrophe anywhere made aapt2
    // reject the string outright ("unescaped apostrophe
    // in string": "Bob's App" could not build), a
    // backslash was silently eaten as an escape
    // ("C:\\path" shipped as "C:path"), and interior
    // newline/tab whitespace was collapsed. All verified
    // against aapt2 compile+link+dump; quoting keeps
    // each literal (the quoted path below already
    // escapes backslashes and quotes for aapt2).
    let needs_quote = s.starts_with('@')
        || s.starts_with('?')
        || s.starts_with(char::is_whitespace)
        || s.ends_with(char::is_whitespace)
        || s.contains('\'')
        || s.contains('\\')
        || s.contains('\n')
        || s.contains('\r')
        || s.contains('\t');
    if !needs_quote {
        return xml_escape(s);
    }
    // Inside the quotes, aapt2 still processes backslash
    // escapes, so escape backslashes first; a literal
    // double quote must reach aapt2 as \" (written
    // \&quot; in the XML source).
    let escaped = xml_escape(&s.replace('\\', "\\\\")).replace("&quot;", "\\&quot;");
    format!("\"{escaped}\"")
}

/// XML comment text: `--` is illegal inside comments.
fn xml_comment(s: &str) -> String {
    // closure57-d: one replace pass turned "---" into
    // "- --", still containing the illegal "--" (a
    // permission reason or display name with three
    // hyphens broke the generated manifest). Repeat
    // until no "--" remains.
    let mut text = s.to_string();
    while text.contains("--") {
        text = text.replace("--", "- -");
    }
    xml_escape(&text)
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
    // closure61-d: dedup keyed on the raw declared name,
    // so aliases of one permission ("mic" +
    // "microphone", "location" + "location_precise")
    // both reached the manifest and emitted duplicate
    // <uses-permission> entries. Key on the normalized
    // name, keeping a declaration that carries a reason.
    let mut out: Vec<&Permission> = Vec::new();
    for perm in &cfg.permissions {
        let key = normalize_permission(&perm.name);
        match out
            .iter()
            .position(|p| normalize_permission(&p.name) == key)
        {
            Some(at) => {
                if out[at].reason.trim().is_empty() && !perm.reason.trim().is_empty() {
                    out[at] = perm;
                }
            }
            None => out.push(perm),
        }
    }
    out
}

/// closure64-d: background_location alone can never
/// be granted. Android (API 29+) auto-denies a
/// background request until a foreground location
/// grant (ACCESS_FINE/COARSE_LOCATION) exists, and
/// iOS Always authorization likewise needs the
/// WhenInUse usage key -- but the manifest/plist
/// generated from a background-only declaration
/// contained neither, with no named error. Refuse
/// until a foreground location permission is
/// declared alongside it (silently adding an
/// undeclared foreground grant would expand the
/// declared permission set). Shared by generation
/// and `mobile init`, which scaffolds the manifest
/// directly and bypassed ensure_generatable.
fn check_background_location<'a>(names: impl Iterator<Item = &'a str>) -> MResult<()> {
    let declared: Vec<String> = names.map(normalize_permission).collect();
    let has_background = declared.iter().any(|n| n == "background_location");
    let has_foreground = declared.iter().any(|n| {
        matches!(
            n.as_str(),
            "location" | "location_precise" | "location_approximate"
        )
    });
    if has_background && !has_foreground {
        return Err(MobileError::refused(
            "background_location needs a foreground location permission declared too (location, location_precise or location_approximate): Android grants background location only after foreground location, and iOS Always needs the WhenInUse usage description; a background-only declaration can never be granted",
        ));
    }
    Ok(())
}

/// closure68-d: `mobile init` validates the display
/// name (non-empty, at most 64 chars, no controls),
/// but a hand-edited yev.toml bypassed it entirely:
/// name = "   " generated a blank launcher label,
/// notification title and accessibility host name
/// with no error anywhere, and an unbounded name was
/// spliced whole into the manifest comment, strings
/// and shim literals. Same rule at generation/check.
fn display_name_error(cfg: &MobileConfig) -> Option<String> {
    let name = &cfg.display_name;
    if name.trim().is_empty() || name.chars().count() > 64 || name.chars().any(|c| c.is_control()) {
        Some(format!(
            "invalid display name `{name}` in [mobile] (need 1-64 characters, not blank, no control characters)"
        ))
    } else {
        None
    }
}

/// closure68-d: a declared icon_color that is not
/// #RRGGBB was silently replaced by a derived palette
/// colour -- the generated icon simply was not the
/// colour the developer declared, with no warning in
/// check or generation. Empty means "derive" and
/// stays valid.
fn icon_color_error(cfg: &MobileConfig) -> Option<String> {
    let declared = cfg.icon_color.trim();
    if declared.is_empty()
        || (declared.len() == 7
            && declared.starts_with('#')
            && declared[1..].chars().all(|c| c.is_ascii_hexdigit()))
    {
        None
    } else {
        Some(format!(
            "invalid icon_color `{declared}` in [mobile] (need #RRGGBB, or remove the key for a derived colour)"
        ))
    }
}

/// closure68-d: min_ios format, shared by check and
/// generation. `mobile check` named min_ios =
/// "banana" an error, but `mobile ios` generated an
/// Info.plist with MinimumOSVersion "banana" anyway
/// (the closure54-d SDK-validation class, still
/// present on the iOS side).
fn min_ios_error(cfg: &MobileConfig) -> Option<String> {
    let raw = cfg.min_ios.as_ref()?;
    let parts: Vec<&str> = raw.trim().split('.').collect();
    let valid = (1..=2).contains(&parts.len())
        && parts
            .iter()
            .all(|p| !p.is_empty() && p.chars().all(|c| c.is_ascii_digit()));
    if valid {
        None
    } else {
        Some(format!("min_ios `{raw}` is not a version like \"15.0\""))
    }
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
            "invalid applicationId `{}` (need at least two dot-separated segments, each starting with a letter, letters/digits/underscores only, no Java reserved word as a segment)",
            cfg.app_id()
        )));
    }
    if platform == "ios" && !valid_ios_id(cfg.ios_id()) {
        return Err(MobileError::refused(format!(
            "invalid BundleIdentifier `{}` (need at least two dot-separated segments of letters/digits/hyphens, no underscores)",
            cfg.ios_id()
        )));
    }
    // closure68-d: see display_name_error /
    // icon_color_error / min_ios_error above.
    if let Some(error) = display_name_error(cfg) {
        return Err(MobileError::refused(error));
    }
    if platform == "android" {
        if let Some(error) = icon_color_error(cfg) {
            return Err(MobileError::refused(error));
        }
    }
    if platform == "ios" {
        if let Some(error) = min_ios_error(cfg) {
            return Err(MobileError::refused(error));
        }
    }
    // closure54-d: generation did not validate SDK
    // levels at all (build_android did, `mobile android`
    // did not): min_android = "abc" silently defaulted,
    // 0 / 999 / target < min produced an uninstallable
    // manifest with no named error.
    if platform == "android" {
        for (key, raw) in [
            ("min_android", &cfg.min_android),
            ("target_android", &cfg.target_android),
        ] {
            if let Some(raw) = raw {
                match raw.trim().parse::<u32>() {
                    Ok(v) if (21..=35).contains(&v) => {}
                    _ => {
                        return Err(MobileError::refused(format!(
                            "{key} `{raw}` is not a supported Android API level (21-35)"
                        )));
                    }
                }
            }
        }
        if cfg.target_android_sdk() < cfg.min_android_sdk() {
            return Err(MobileError::refused(format!(
                "target_android = {} is below min_android = {}",
                cfg.target_android_sdk(),
                cfg.min_android_sdk()
            )));
        }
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
    check_background_location(dedup_permissions(cfg).iter().map(|p| p.name.as_str()))?;
    if platform == "ios" && cfg.data.is_empty() {
        return Err(MobileError::refused(
            "privacy inventory is missing ([mobile.privacy] is empty); refusing to generate a PrivacyInfo.xcprivacy that claims no data is collected",
        ));
    }
    Ok(())
}

/// Deep-link scheme derived from the package name
/// (`my-store` -> `mystore://app/...`), never a reserved scheme.
fn android_scheme(cfg: &MobileConfig) -> String {
    let slug: String = cfg
        .package_name
        .chars()
        .filter(|c| c.is_ascii_alphanumeric())
        .collect::<String>()
        .to_lowercase();
    let reserved = [
        "http",
        "https",
        "file",
        "content",
        "android",
        "intent",
        "market",
        "tel",
        "sms",
        "mailto",
        "data",
        "javascript",
    ];
    if slug.is_empty()
        || slug.chars().next().is_some_and(|c| c.is_ascii_digit())
        || reserved.contains(&slug.as_str())
    {
        format!("yev{slug}")
    } else {
        slug
    }
}

/// Generated launcher-icon identity. Every app gets its own
/// motif and two identity colours: declared `[mobile]`
/// icon_style/icon_color/icon_color2 win, known app names map
/// to their product motif, and any other app derives a stable
/// motif/palette from its name+id — never one uniform mark.
#[derive(Debug, Clone)]
struct IconIdentity {
    style: &'static str,
    color: String,
    color2: String,
}

fn valid_icon_hex(value: &str) -> Option<String> {
    let v = value.trim();
    if v.len() == 7 && v.starts_with('#') && v[1..].chars().all(|c| c.is_ascii_hexdigit()) {
        Some(v.to_uppercase())
    } else {
        None
    }
}

fn icon_identity(cfg: &MobileConfig) -> IconIdentity {
    let hay = format!("{} {}", cfg.display_name, cfg.app_id()).to_lowercase();
    let known: Option<(&str, &str, &str)> = if hay.contains("نبض") || hay.contains("nabdh") {
        Some(("pulse", "#7C3AED", "#D946EF"))
    } else if hay.contains("سوق") || hay.contains("souq") {
        Some(("cart", "#F97316", "#EF4444"))
    } else if hay.contains("طقس") || hay.contains("taqsi") {
        Some(("sun", "#FF5E3A", "#DB2777"))
    } else if hay.contains("صرف") || hay.contains("sarfi") {
        Some(("coin", "#7C3AED", "#D946EF"))
    } else if hay.contains("مكتب") || hay.contains("maktab") {
        Some(("book", "#059669", "#EAB308"))
    } else if hay.contains("لياق") || hay.contains("صحت") || hay.contains("liyaqa") {
        Some(("heart", "#E11D48", "#F97316"))
    } else if hay.contains("وسائط") || hay.contains("wasait") || hay.contains("media") {
        Some(("media", "#2563EB", "#9333EA"))
    } else {
        None
    };
    let (mut style, mut color, mut color2) = match known {
        Some((st, c1, c2)) => (st, c1.to_string(), c2.to_string()),
        None => {
            const CHOICES: [(&str, &str, &str); 8] = [
                ("star", "#7C3AED", "#EC4899"),
                ("leaf", "#16A34A", "#84CC16"),
                ("wave", "#0284C7", "#6366F1"),
                ("pulse", "#0F766E", "#2563EB"),
                ("awning", "#D97706", "#DC2626"),
                ("sun", "#EA580C", "#DB2777"),
                ("book", "#0F766E", "#EAB308"),
                ("media", "#1D4ED8", "#9333EA"),
            ];
            let mut hash: u32 = 2166136261;
            for byte in hay.bytes() {
                hash ^= u32::from(byte);
                hash = hash.wrapping_mul(16777619);
            }
            let (st, c1, c2) = CHOICES[(hash as usize) % CHOICES.len()];
            (st, c1.to_string(), c2.to_string())
        }
    };
    match cfg.icon_style.trim().to_lowercase().as_str() {
        "pulse" => style = "pulse",
        "cart" | "market" | "shop" => style = "cart",
        "awning" => style = "awning",
        "sun" | "weather" => style = "sun",
        "coin" | "currency" => style = "coin",
        "book" | "library" => style = "book",
        "heart" | "fitness" => style = "heart",
        "media" | "video" => style = "media",
        "star" => style = "star",
        "leaf" => style = "leaf",
        "wave" => style = "wave",
        _ => {}
    }
    if let Some(c) = valid_icon_hex(&cfg.icon_color) {
        color = c;
    }
    if let Some(c) = valid_icon_hex(&cfg.icon_color2) {
        color2 = c;
    }
    IconIdentity {
        style,
        color,
        color2,
    }
}

fn android_icon_color(cfg: &MobileConfig) -> String {
    icon_identity(cfg).color
}

fn android_icon_accent_int(cfg: &MobileConfig) -> i64 {
    i64::from_str_radix(&android_icon_color(cfg)[1..], 16).unwrap_or(0x7C3AED)
}

fn icon_background_vector(id: &IconIdentity) -> String {
    format!(
        "<?xml version=\"1.0\" encoding=\"utf-8\"?>\n<vector xmlns:android=\"http://schemas.android.com/apk/res/android\" android:width=\"108dp\" android:height=\"108dp\" android:viewportWidth=\"108\" android:viewportHeight=\"108\">\n<path android:fillColor=\"{}\" android:pathData=\"M0,0 L108,0 L108,108 L0,108 Z\" />\n<path android:fillColor=\"{}\" android:fillAlpha=\"0.88\" android:pathData=\"M0,108 L108,18 L108,108 Z\" />\n<path android:fillColor=\"#FFFFFF\" android:fillAlpha=\"0.16\" android:pathData=\"M84,6 m-30,0 a30,30 0 1,0 60,0 a30,30 0 1,0 -60,0\" />\n<path android:fillColor=\"#000000\" android:fillAlpha=\"0.14\" android:pathData=\"M0,92 L108,78 L108,108 L0,108 Z\" />\n</vector>\n",
        id.color, id.color2
    )
}

fn icon_foreground_vector(id: &IconIdentity) -> String {
    let a = &id.color;
    let b = &id.color2;
    let paths = match id.style {
        "pulse" => format!(
            "<path android:fillColor=\"#FFFFFF\" android:pathData=\"M54,80 C38,66 29,57 29,45 C29,35 36,29 44,29 C49,29 52,32 54,35 C56,32 59,29 64,29 C72,29 79,35 79,45 C79,57 70,66 54,80 Z\" /><path android:strokeColor=\"{a}\" android:strokeWidth=\"5\" android:strokeLineCap=\"round\" android:strokeLineJoin=\"round\" android:pathData=\"M35,54 L46,54 L50,43 L57,64 L61,54 L73,54\" />"
        ),
        "cart" => format!(
            "<path android:fillColor=\"#FFD166\" android:pathData=\"M27,34 L38,27 L48,34 L58,27 L68,34 L78,27 L84,38 L27,38 Z\" /><path android:fillColor=\"#FFFFFF\" android:pathData=\"M31,43 L79,43 L74,68 L39,68 Z\" /><path android:strokeColor=\"{b}\" android:strokeWidth=\"4\" android:strokeLineCap=\"round\" android:pathData=\"M43,48 L45,63 M55,48 L55,63 M67,48 L65,63\" /><path android:fillColor=\"#FFFFFF\" android:pathData=\"M43,76 m-5,0 a5,5 0 1,0 10,0 a5,5 0 1,0 -10,0 M69,76 m-5,0 a5,5 0 1,0 10,0 a5,5 0 1,0 -10,0\" />"
        ),
        "sun" => "<path android:strokeColor=\"#FFD166\" android:strokeWidth=\"6\" android:strokeLineCap=\"round\" android:pathData=\"M54,20 L54,29 M30,30 L37,37 M78,30 L71,37 M22,54 L31,54 M86,54 L77,54\" /><path android:fillColor=\"#FFC93C\" android:pathData=\"M54,34 m-17,0 a17,17 0 1,0 34,0 a17,17 0 1,0 -34,0\" /><path android:fillColor=\"#FFFFFF\" android:pathData=\"M34,76 C27,76 23,71 25,66 C27,61 33,59 38,61 C41,55 49,52 55,55 C63,52 71,57 72,64 C78,65 81,70 78,75 C76,78 72,79 68,78 L38,78 C36,78 35,77 34,76 Z\" />".to_string(),
        "coin" => format!(
            "<path android:fillColor=\"#FFC93C\" android:pathData=\"M54,27 m-27,0 a27,27 0 1,0 54,0 a27,27 0 1,0 -54,0\" /><path android:strokeColor=\"#B45309\" android:strokeWidth=\"3\" android:pathData=\"M54,34 m-20,0 a20,20 0 1,0 40,0 a20,20 0 1,0 -40,0\" /><path android:fillColor=\"{a}\" android:pathData=\"M39,47 L61,47 L61,41 L72,50 L61,59 L61,53 L39,53 Z\" /><path android:fillColor=\"{b}\" android:pathData=\"M69,61 L47,61 L47,55 L36,64 L47,73 L47,67 L69,67 Z\" />"
        ),
        "book" => "<path android:fillColor=\"#FFFFFF\" android:pathData=\"M54,34 C47,29 38,28 29,31 L29,76 C38,73 47,74 54,79 Z\" /><path android:fillColor=\"#FEF3C7\" android:pathData=\"M54,34 C61,29 70,28 79,31 L79,76 C70,73 61,74 54,79 Z\" /><path android:strokeColor=\"#D97706\" android:strokeWidth=\"4\" android:strokeLineCap=\"round\" android:pathData=\"M54,34 L54,79\" /><path android:strokeColor=\"#059669\" android:strokeWidth=\"4\" android:strokeLineCap=\"round\" android:pathData=\"M36,43 L47,42 M36,54 L47,53 M36,65 L47,64\" /><path android:strokeColor=\"#D97706\" android:strokeWidth=\"4\" android:strokeLineCap=\"round\" android:pathData=\"M61,42 L72,43 M61,53 L72,54 M61,64 L72,65\" />".to_string(),
        "heart" => format!(
            "<path android:fillColor=\"#FFFFFF\" android:pathData=\"M54,78 C36,67 27,57 27,44 C27,34 34,27 43,27 C48,27 52,30 54,34 C56,30 60,27 65,27 C74,27 81,34 81,44 C81,57 72,67 54,82 Z\" /><path android:strokeColor=\"{a}\" android:strokeWidth=\"5\" android:strokeLineCap=\"round\" android:strokeLineJoin=\"round\" android:pathData=\"M33,54 L45,54 L49,42 L57,66 L62,54 L75,54\" /><path android:strokeColor=\"#FFFFFF\" android:strokeWidth=\"6\" android:strokeLineCap=\"round\" android:pathData=\"M38,88 L70,88\" /><path android:fillColor=\"#FFFFFF\" android:pathData=\"M30,80 L38,80 L38,96 L30,96 Z M70,80 L78,80 L78,96 L70,96 Z\" />"
        ),
        "media" => format!(
            "<path android:fillColor=\"#FFFFFF\" android:pathData=\"M54,54 m-27,0 a27,27 0 1,0 54,0 a27,27 0 1,0 -54,0\" /><path android:fillColor=\"{a}\" android:pathData=\"M46,40 L68,54 L46,68 Z\" /><path android:fillColor=\"#22D3EE\" android:pathData=\"M73,24 L88,24 L88,39 L73,39 Z\" /><path android:fillColor=\"#FFFFFF\" android:pathData=\"M76,36 L81,29 L84,33 L86,31 L87,36 Z\" /><path android:fillColor=\"#FACC15\" android:pathData=\"M25,72 m-6,0 a6,6 0 1,0 12,0 a6,6 0 1,0 -12,0\" /><path android:strokeColor=\"#FACC15\" android:strokeWidth=\"4\" android:strokeLineCap=\"round\" android:pathData=\"M31,72 L31,54 L42,58\" />"
        ),
        "leaf" => "<path android:fillColor=\"#FFFFFF\" android:pathData=\"M78,28 C58,29 39,38 33,57 C29,70 34,80 44,81 C64,82 78,62 78,28 Z\" /><path android:strokeColor=\"#16A34A\" android:strokeWidth=\"5\" android:strokeLineCap=\"round\" android:pathData=\"M36,76 C47,61 60,46 74,34\" />".to_string(),
        "wave" => "<path android:strokeColor=\"#FFFFFF\" android:strokeWidth=\"7\" android:strokeLineCap=\"round\" android:pathData=\"M24,44 C36,32 46,56 58,44 C68,34 76,42 84,38\" /><path android:strokeColor=\"#7DD3FC\" android:strokeWidth=\"7\" android:strokeLineCap=\"round\" android:pathData=\"M24,64 C36,52 46,76 58,64 C68,54 76,62 84,58\" />".to_string(),
        "awning" => format!(
            "<path android:fillColor=\"#FFFFFF\" android:pathData=\"M28,36 L80,36 L86,52 L22,52 Z\" /><path android:fillColor=\"{b}\" android:pathData=\"M41,36 L54,36 L54,52 L38,52 Z M67,36 L80,36 L86,52 L70,52 Z\" /><path android:strokeColor=\"#FFFFFF\" android:strokeWidth=\"6\" android:strokeLineCap=\"round\" android:pathData=\"M34,58 L34,78 M74,58 L74,78 M34,78 L74,78\" />"
        ),
        _ => "<path android:fillColor=\"#FFFFFF\" android:pathData=\"M54,26 L62,45 L82,47 L66,60 L71,80 L54,69 L37,80 L42,60 L26,47 L46,45 Z\" />".to_string(),
    };
    format!(
        "<?xml version=\"1.0\" encoding=\"utf-8\"?>\n<vector xmlns:android=\"http://schemas.android.com/apk/res/android\" android:width=\"108dp\" android:height=\"108dp\" android:viewportWidth=\"108\" android:viewportHeight=\"108\">\n{paths}\n</vector>\n"
    )
}

// Tiny RGBA rasteriser for the legacy density PNGs, drawing
// the same identity as the adaptive vector icon.
type Rgba = (u8, u8, u8, u8);

fn hex_rgba(hex: &str, alpha: u8) -> Rgba {
    let n = i64::from_str_radix(&hex[1..], 16).unwrap_or(0);
    (
        ((n >> 16) & 255) as u8,
        ((n >> 8) & 255) as u8,
        (n & 255) as u8,
        alpha,
    )
}

#[derive(Clone)]
enum IconShape {
    Circle(f32, f32, f32, Rgba),
    Ring(f32, f32, f32, f32, Rgba),
    Rect(f32, f32, f32, f32, f32, Rgba),
    Poly(Vec<(f32, f32)>, Rgba),
    Line(f32, f32, f32, f32, f32, Rgba),
}

fn icon_shapes(id: &IconIdentity) -> Vec<IconShape> {
    let a = hex_rgba(&id.color, 255);
    let b = hex_rgba(&id.color2, 255);
    let w = (255, 255, 255, 255);
    let gold = (255, 201, 60, 255);
    let heart = |c: Rgba| {
        vec![
            IconShape::Circle(42.0, 43.0, 14.0, c),
            IconShape::Circle(66.0, 43.0, 14.0, c),
            IconShape::Poly(vec![(29.0, 48.0), (79.0, 48.0), (54.0, 82.0)], c),
        ]
    };
    let pulse = |c: Rgba| {
        vec![
            IconShape::Line(34.0, 54.0, 45.0, 54.0, 5.0, c),
            IconShape::Line(45.0, 54.0, 50.0, 42.0, 5.0, c),
            IconShape::Line(50.0, 42.0, 57.0, 66.0, 5.0, c),
            IconShape::Line(57.0, 66.0, 62.0, 54.0, 5.0, c),
            IconShape::Line(62.0, 54.0, 74.0, 54.0, 5.0, c),
        ]
    };
    match id.style {
        "pulse" => {
            let mut v = heart(w);
            v.extend(pulse(a));
            v
        }
        "heart" => {
            let mut v = heart(w);
            v.extend(pulse(a));
            v.push(IconShape::Line(38.0, 88.0, 70.0, 88.0, 6.0, w));
            v.push(IconShape::Rect(29.0, 79.0, 9.0, 18.0, 3.0, w));
            v.push(IconShape::Rect(70.0, 79.0, 9.0, 18.0, 3.0, w));
            v
        }
        "cart" => vec![
            IconShape::Poly(
                vec![
                    (26.0, 38.0),
                    (32.0, 27.0),
                    (43.0, 34.0),
                    (54.0, 27.0),
                    (65.0, 34.0),
                    (76.0, 27.0),
                    (84.0, 38.0),
                ],
                gold,
            ),
            IconShape::Poly(
                vec![(31.0, 43.0), (79.0, 43.0), (74.0, 68.0), (39.0, 68.0)],
                w,
            ),
            IconShape::Line(44.0, 48.0, 46.0, 63.0, 4.0, b),
            IconShape::Line(55.0, 48.0, 55.0, 63.0, 4.0, b),
            IconShape::Line(66.0, 48.0, 64.0, 63.0, 4.0, b),
            IconShape::Circle(43.0, 76.0, 5.0, w),
            IconShape::Circle(69.0, 76.0, 5.0, w),
        ],
        "sun" => {
            let mut v = Vec::new();
            for (x1, y1, x2, y2) in [
                (54., 18., 54., 28.),
                (28., 28., 36., 36.),
                (80., 28., 72., 36.),
                (20., 54., 30., 54.),
                (88., 54., 78., 54.),
            ] {
                v.push(IconShape::Line(x1, y1, x2, y2, 6.0, gold));
            }
            v.push(IconShape::Circle(54.0, 50.0, 18.0, gold));
            v.push(IconShape::Circle(42.0, 70.0, 12.0, w));
            v.push(IconShape::Circle(58.0, 66.0, 15.0, w));
            v.push(IconShape::Circle(70.0, 71.0, 10.0, w));
            v.push(IconShape::Rect(34.0, 68.0, 44.0, 12.0, 6.0, w));
            v
        }
        "coin" => vec![
            IconShape::Circle(54.0, 54.0, 28.0, gold),
            IconShape::Ring(54.0, 54.0, 21.0, 3.0, (180, 83, 9, 255)),
            IconShape::Poly(
                vec![
                    (38., 46.),
                    (61., 46.),
                    (61., 40.),
                    (73., 50.),
                    (61., 60.),
                    (61., 54.),
                    (38., 54.),
                ],
                a,
            ),
            IconShape::Poly(
                vec![
                    (70., 62.),
                    (47., 62.),
                    (47., 56.),
                    (35., 66.),
                    (47., 76.),
                    (47., 70.),
                    (70., 70.),
                ],
                b,
            ),
        ],
        "book" => vec![
            IconShape::Rect(28.0, 30.0, 26.0, 48.0, 5.0, w),
            IconShape::Rect(54.0, 30.0, 26.0, 48.0, 5.0, (254, 243, 199, 255)),
            IconShape::Line(54.0, 32.0, 54.0, 78.0, 4.0, (217, 119, 6, 255)),
            IconShape::Line(35.0, 43.0, 47.0, 43.0, 4.0, (5, 150, 105, 255)),
            IconShape::Line(35.0, 54.0, 47.0, 54.0, 4.0, (5, 150, 105, 255)),
            IconShape::Line(35.0, 65.0, 47.0, 65.0, 4.0, (5, 150, 105, 255)),
            IconShape::Line(61.0, 43.0, 73.0, 43.0, 4.0, (217, 119, 6, 255)),
            IconShape::Line(61.0, 54.0, 73.0, 54.0, 4.0, (217, 119, 6, 255)),
            IconShape::Line(61.0, 65.0, 73.0, 65.0, 4.0, (217, 119, 6, 255)),
        ],
        "media" => vec![
            IconShape::Circle(52.0, 55.0, 28.0, w),
            IconShape::Poly(vec![(44., 40.), (68., 55.), (44., 70.)], a),
            IconShape::Rect(72.0, 22.0, 17.0, 17.0, 3.0, (34, 211, 238, 255)),
            IconShape::Poly(
                vec![(75., 36.), (80., 28.), (83., 33.), (85., 31.), (87., 36.)],
                w,
            ),
            IconShape::Circle(25.0, 74.0, 6.0, (250, 204, 21, 255)),
            IconShape::Line(31.0, 74.0, 31.0, 55.0, 4.0, (250, 204, 21, 255)),
            IconShape::Line(31.0, 55.0, 43.0, 59.0, 4.0, (250, 204, 21, 255)),
        ],
        "leaf" => vec![
            IconShape::Circle(56.0, 52.0, 27.0, w),
            IconShape::Poly(vec![(34., 78.), (78., 28.), (82., 82.)], w),
            IconShape::Line(36.0, 76.0, 74.0, 34.0, 5.0, (22, 163, 74, 255)),
        ],
        "wave" => vec![
            IconShape::Line(24.0, 46.0, 42.0, 36.0, 7.0, w),
            IconShape::Line(42.0, 36.0, 58.0, 50.0, 7.0, w),
            IconShape::Line(58.0, 50.0, 84.0, 38.0, 7.0, w),
            IconShape::Line(24.0, 66.0, 42.0, 56.0, 7.0, (125, 211, 252, 255)),
            IconShape::Line(42.0, 56.0, 58.0, 70.0, 7.0, (125, 211, 252, 255)),
            IconShape::Line(58.0, 70.0, 84.0, 58.0, 7.0, (125, 211, 252, 255)),
        ],
        "awning" => vec![
            IconShape::Poly(vec![(28., 35.), (80., 35.), (87., 53.), (21., 53.)], w),
            IconShape::Poly(vec![(42., 35.), (54., 35.), (54., 53.), (38., 53.)], b),
            IconShape::Poly(vec![(67., 35.), (80., 35.), (87., 53.), (70., 53.)], b),
            IconShape::Line(34.0, 58.0, 34.0, 79.0, 6.0, w),
            IconShape::Line(74.0, 58.0, 74.0, 79.0, 6.0, w),
            IconShape::Line(34.0, 79.0, 74.0, 79.0, 6.0, w),
        ],
        _ => vec![IconShape::Poly(
            vec![
                (54., 25.),
                (62., 45.),
                (83., 47.),
                (67., 60.),
                (72., 81.),
                (54., 69.),
                (36., 81.),
                (41., 60.),
                (25., 47.),
                (46., 45.),
            ],
            w,
        )],
    }
}

fn shape_contains(shape: &IconShape, x: f32, y: f32) -> Option<Rgba> {
    match shape {
        IconShape::Circle(cx, cy, r, c) => {
            ((x - cx).powi(2) + (y - cy).powi(2) <= r * r).then_some(*c)
        }
        IconShape::Ring(cx, cy, r, width, c) => {
            let d = ((x - cx).powi(2) + (y - cy).powi(2)).sqrt();
            ((d - r).abs() <= width / 2.0).then_some(*c)
        }
        IconShape::Rect(rx, ry, w, h, radius, c) => {
            let qx = (x - (rx + w / 2.0)).abs() - (w / 2.0 - radius);
            let qy = (y - (ry + h / 2.0)).abs() - (h / 2.0 - radius);
            let outside = (qx.max(0.0).powi(2) + qy.max(0.0).powi(2)).sqrt();
            (outside + qx.max(qy).min(0.0) <= *radius).then_some(*c)
        }
        IconShape::Poly(points, c) => {
            let mut inside = false;
            let mut j = points.len() - 1;
            for i in 0..points.len() {
                let (xi, yi) = points[i];
                let (xj, yj) = points[j];
                if (yi > y) != (yj > y) && x < (xj - xi) * (y - yi) / (yj - yi) + xi {
                    inside = !inside;
                }
                j = i;
            }
            inside.then_some(*c)
        }
        IconShape::Line(x1, y1, x2, y2, width, c) => {
            let dx = x2 - x1;
            let dy = y2 - y1;
            let t = (((x - x1) * dx + (y - y1) * dy) / (dx * dx + dy * dy)).clamp(0.0, 1.0);
            let px = x1 + t * dx;
            let py = y1 + t * dy;
            (((x - px).powi(2) + (y - py).powi(2)).sqrt() <= width / 2.0).then_some(*c)
        }
    }
}

fn blend(dst: &mut [f32; 4], src: Rgba) {
    let a = f32::from(src.3) / 255.0;
    for (i, v) in [src.0, src.1, src.2].iter().enumerate() {
        dst[i] = f32::from(*v) * a + dst[i] * (1.0 - a);
    }
    dst[3] = 255.0;
}

fn icon_png_bytes(id: &IconIdentity, size: u32) -> Vec<u8> {
    let shapes = icon_shapes(id);
    let c1 = hex_rgba(&id.color, 255);
    let c2 = hex_rgba(&id.color2, 255);
    let mut raw = Vec::with_capacity((size * (size * 4 + 1)) as usize);
    for py in 0..size {
        raw.push(0);
        for px in 0..size {
            let mut acc = [0.0f32; 4];
            for sy in 0..4 {
                for sx in 0..4 {
                    let x = (px as f32 + (sx as f32 + 0.5) / 4.0) * 108.0 / size as f32;
                    let y = (py as f32 + (sy as f32 + 0.5) / 4.0) * 108.0 / size as f32;
                    let t = ((x + y) / 216.0).clamp(0.0, 1.0);
                    let mut pxv = [
                        f32::from(c1.0) + (f32::from(c2.0) - f32::from(c1.0)) * t,
                        f32::from(c1.1) + (f32::from(c2.1) - f32::from(c1.1)) * t,
                        f32::from(c1.2) + (f32::from(c2.2) - f32::from(c1.2)) * t,
                        255.0,
                    ];
                    if ((x - 84.0).powi(2) + (y - 8.0).powi(2)).sqrt() < 34.0 {
                        blend(&mut pxv, (255, 255, 255, 36));
                    }
                    if y > 92.0 {
                        blend(&mut pxv, (0, 0, 0, 30));
                    }
                    for shape in &shapes {
                        if let Some(c) = shape_contains(shape, x, y) {
                            blend(&mut pxv, c);
                        }
                    }
                    for i in 0..4 {
                        acc[i] += pxv[i] / 16.0;
                    }
                }
            }
            for v in acc {
                raw.push(v.round().clamp(0.0, 255.0) as u8);
            }
        }
    }
    png_encode_rgba(size, size, &raw)
}

fn png_encode_rgba(width: u32, height: u32, raw: &[u8]) -> Vec<u8> {
    fn crc32(bytes: &[u8]) -> u32 {
        let mut crc = 0xFFFF_FFFFu32;
        for &byte in bytes {
            crc ^= u32::from(byte);
            for _ in 0..8 {
                crc = if crc & 1 != 0 {
                    (crc >> 1) ^ 0xEDB8_8320
                } else {
                    crc >> 1
                };
            }
        }
        !crc
    }
    fn chunk(out: &mut Vec<u8>, kind: &[u8; 4], data: &[u8]) {
        out.extend_from_slice(&(data.len() as u32).to_be_bytes());
        out.extend_from_slice(kind);
        out.extend_from_slice(data);
        let mut crc_data = kind.to_vec();
        crc_data.extend_from_slice(data);
        out.extend_from_slice(&crc32(&crc_data).to_be_bytes());
    }
    let mut png = b"\x89PNG\r\n\x1a\n".to_vec();
    let mut ihdr = Vec::new();
    ihdr.extend_from_slice(&width.to_be_bytes());
    ihdr.extend_from_slice(&height.to_be_bytes());
    ihdr.extend_from_slice(&[8, 6, 0, 0, 0]);
    chunk(&mut png, b"IHDR", &ihdr);
    // zlib stream of stored (uncompressed) deflate blocks.
    let mut idat = vec![0x78, 0x01];
    let mut offset = 0;
    while offset < raw.len() {
        let take = (raw.len() - offset).min(65535);
        let last = offset + take == raw.len();
        idat.push(if last { 1 } else { 0 });
        idat.extend_from_slice(&(take as u16).to_le_bytes());
        idat.extend_from_slice(&(!(take as u16)).to_le_bytes());
        idat.extend_from_slice(&raw[offset..offset + take]);
        offset += take;
    }
    let (mut a, mut b) = (1u32, 0u32);
    for &byte in raw {
        a = (a + u32::from(byte)) % 65521;
        b = (b + a) % 65521;
    }
    idat.extend_from_slice(&((b << 16) | a).to_be_bytes());
    chunk(&mut png, b"IDAT", &idat);
    chunk(&mut png, b"IEND", &[]);
    png
}

/// Optional hardware features implied by the declared
/// permissions only, all `required=false` so the app installs
/// everywhere and reports capability honestly at runtime.
fn android_features(cfg: &MobileConfig) -> Vec<&'static str> {
    let mut features = vec!["android.hardware.touchscreen"];
    for perm in dedup_permissions(cfg) {
        let implied: &[&'static str] = match normalize_permission(&perm.name).as_str() {
            "camera" => &["android.hardware.camera.any"],
            "location" | "location_precise" | "location_approximate" | "background_location" => {
                &["android.hardware.location", "android.hardware.location.gps"]
            }
            "microphone" => &["android.hardware.microphone"],
            "biometrics" => &[
                "android.hardware.fingerprint",
                "android.hardware.biometrics.face",
            ],
            "bluetooth" => &[
                "android.hardware.bluetooth",
                "android.hardware.bluetooth_le",
            ],
            "nfc" => &["android.hardware.nfc"],
            "body_sensors" => &["android.hardware.sensor.heartrate"],
            "activity_recognition" => &[
                "android.hardware.sensor.stepcounter",
                "android.hardware.sensor.stepdetector",
            ],
            _ => &[],
        };
        for feature in implied {
            if !features.contains(feature) {
                features.push(feature);
            }
        }
    }
    features
}

/// The general Android manifest: toolchain Java shim activity
/// (`<applicationId>.YevActivity`, the FlutterActivity role — it
/// exists only because AccessibilityNodeProvider, onNewIntent
/// and onActivityResult cannot be reached from native code),
/// file/share providers under this app's own authorities, the
/// generated icon, and exactly the permissions declared in
/// yev.toml (each with its reason as a comment).
fn android_manifest_version(cfg: &MobileConfig, version_code: u32, version_name: &str) -> String {
    let app_id = cfg.app_id();
    let mut out = String::new();
    out.push_str("<?xml version=\"1.0\" encoding=\"utf-8\"?>\n");
    out.push_str(&format!(
        "<!-- Generated by `yevc mobile android` / `yevc mobile build` from\n     yev.toml [mobile] for {} ({}). Only permissions declared\n     there (each with a reason) appear below. -->\n",
        xml_comment(&cfg.display_name),
        xml_comment(app_id)
    ));
    out.push_str(&format!(
        "<manifest xmlns:android=\"http://schemas.android.com/apk/res/android\"\n    package=\"{}\"\n    android:versionCode=\"{version_code}\"\n    android:versionName=\"{}\">\n",
        xml_escape(app_id),
        xml_escape(version_name)
    ));
    out.push_str(&format!(
        "    <uses-sdk android:minSdkVersion=\"{}\" android:targetSdkVersion=\"{}\" />\n",
        cfg.min_android_sdk(),
        cfg.target_android_sdk()
    ));
    // closure61-d: distinct declarations can still share
    // one Android permission (location +
    // location_approximate both emit COARSE); emit each
    // Android permission once.
    let mut emitted_android_perms = BTreeSet::new();
    // closure63-d: BLE scan results are location-gated
    // on both sides of API 31. Pre-31 the session
    // returns PERMISSION_DENIED unless a location
    // grant exists (YevHardwareSessions closure58-d),
    // and from 31 BLUETOOTH_SCAN without the
    // neverForLocation assertion still requires
    // ACCESS_FINE_LOCATION for results -- so a
    // declared-"bluetooth"-only app could never sight
    // anything on any API, with no grantable path.
    // When (and only when) no location permission is
    // declared: assert neverForLocation on the scan
    // permission and emit the legacy fine-location
    // grant capped at API 30. An app that declares
    // location keeps the uncapped grant and no
    // assertion, so beacon-derived location stays
    // possible for it.
    let declared = dedup_permissions(cfg);
    let declares_location = declared.iter().any(|p| {
        matches!(
            normalize_permission(&p.name).as_str(),
            "location" | "location_precise" | "location_approximate" | "background_location"
        )
    });
    for perm in declared {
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
            if !emitted_android_perms.insert(*android_perm) {
                continue;
            }
            // closure54-d: legacy permissions are capped
            // at the last API that uses them, so a modern
            // target does not request obsolete grants.
            let max_sdk = match *android_perm {
                "android.permission.BLUETOOTH" | "android.permission.BLUETOOTH_ADMIN" => {
                    " android:maxSdkVersion=\"30\""
                }
                "android.permission.READ_EXTERNAL_STORAGE" => " android:maxSdkVersion=\"32\"",
                "android.permission.USE_FINGERPRINT" => " android:maxSdkVersion=\"27\"",
                _ => "",
            };
            let scan_flags =
                if *android_perm == "android.permission.BLUETOOTH_SCAN" && !declares_location {
                    " android:usesPermissionFlags=\"neverForLocation\""
                } else {
                    ""
                };
            out.push_str(&format!(
                "    <!-- {}: {} -->\n    <uses-permission android:name=\"{}\"{max_sdk}{scan_flags} />\n",
                xml_comment(&perm.name),
                xml_comment(perm.reason.trim()),
                android_perm
            ));
            if *android_perm == "android.permission.BLUETOOTH_SCAN"
                && !declares_location
                && emitted_android_perms.insert("android.permission.ACCESS_FINE_LOCATION")
            {
                out.push_str(
                    "    <!-- bluetooth: legacy (pre-API 31) BLE scan results need a location grant; capped at API 30, neverForLocation asserted above. -->\n    <uses-permission android:name=\"android.permission.ACCESS_FINE_LOCATION\" android:maxSdkVersion=\"30\" />\n",
                );
            }
        }
    }
    for feature in android_features(cfg) {
        out.push_str(&format!(
            "    <uses-feature android:name=\"{feature}\"\n        android:required=\"false\" />\n"
        ));
    }
    // closure66-d: allowBackup="false" alone does not
    // stop device-to-device transfer on Android 12+
    // (targetSdk 31+) on some manufacturers' devices,
    // so app data could move to a new phone despite
    // the no-backup promise. dataExtractionRules
    // excludes every domain from cloud backup and
    // device transfer (res/xml/data_extraction_rules.xml,
    // generated below from the template copy).
    out.push_str(
        "    <application\n        android:label=\"@string/app_name\"\n        android:icon=\"@mipmap/ic_launcher\"\n        android:roundIcon=\"@mipmap/ic_launcher\"\n        android:hasCode=\"true\"\n        android:extractNativeLibs=\"true\"\n        android:allowBackup=\"false\"\n        android:dataExtractionRules=\"@xml/data_extraction_rules\"\n        android:supportsRtl=\"true\"\n        android:usesCleartextTraffic=\"false\"\n        android:theme=\"@style/YevTheme\">\n",
    );
    // closure44: pure-Java launcher first (no native load):
    // it shows the previous crash reason before YevActivity
    // loads libyev, so an early deterministic crash can
    // still report itself.
    out.push_str(&format!(
        "        <activity android:name=\"{}.YevLauncher\"\n            android:exported=\"true\"\n            android:theme=\"@style/YevTheme\">\n            <intent-filter>\n                <action android:name=\"android.intent.action.MAIN\" />\n                <category android:name=\"android.intent.category.LAUNCHER\" />\n            </intent-filter>\n        </activity>\n",
        xml_escape(app_id)
    ));
    // closure61-d: configChanges also covers keyboard|
    // navigation -- attaching a Bluetooth keyboard (or a
    // d-pad/trackball appearing) otherwise recreated the
    // activity, joining the bridge thread and rebuilding
    // the app mid-session; the YEV canvas handles the
    // resize through the existing insets/size path.
    // closure62-d: mcc|mnc|touchscreen were still
    // missing -- a SIM swap / carrier change (mcc/mnc)
    // or a stylus/touchscreen change recreated the
    // activity the same way. All three are API 1
    // configChanges values, safe at minSdk 21.
    // closure63-d: colorMode (wide-gamut/HDR display
    // change), grammaticalGender (API 34 locale
    // preference) and fontWeightAdjustment (API 31
    // bold-text toggle -- the very fact YevActivity
    // reads for OS_BOLD_TEXT in onConfigurationChanged,
    // which never fired because the activity was
    // recreated instead) were still missing. With
    // them the list is the complete SDK configChanges
    // flag set (attrs_manifest.xml, android-34).
    out.push_str(&format!(
        "        <activity android:name=\"{}.YevActivity\"\n            android:exported=\"true\"\n            android:launchMode=\"singleTop\"\n            android:windowLayoutInDisplayCutoutMode=\"shortEdges\"\n            android:windowSoftInputMode=\"adjustResize\"\n            android:configChanges=\"orientation|keyboardHidden|keyboard|navigation|touchscreen|mcc|mnc|screenSize|density|uiMode|locale|layoutDirection|fontScale|screenLayout|smallestScreenSize|colorMode|grammaticalGender|fontWeightAdjustment\">\n            <meta-data android:name=\"android.app.lib_name\"\n                android:value=\"yev\" />\n            <intent-filter>\n                <action android:name=\"android.intent.action.VIEW\" />\n                <category android:name=\"android.intent.category.DEFAULT\" />\n                <category android:name=\"android.intent.category.BROWSABLE\" />\n                <data android:scheme=\"{}\" android:host=\"app\" />\n            </intent-filter>\n            <intent-filter>\n                <action android:name=\"android.intent.action.SEND\" />\n                <category android:name=\"android.intent.category.DEFAULT\" />\n                <data android:mimeType=\"text/plain\" />\n            </intent-filter>\n        </activity>\n",
        xml_escape(app_id),
        xml_escape(&android_scheme(cfg))
    ));
    out.push_str(&format!(
        "        <provider\n            android:name=\"{0}.YevFileProvider\"\n            android:authorities=\"{0}.fileprovider\"\n            android:exported=\"false\"\n            android:grantUriPermissions=\"true\" />\n        <provider\n            android:name=\"{0}.YevShareProvider\"\n            android:authorities=\"{0}.shareprovider\"\n            android:exported=\"false\"\n            android:grantUriPermissions=\"true\" />\n    </application>\n</manifest>\n",
        xml_escape(app_id)
    ));
    out
}

// ---------------------------------------------------------------------
// General Android bridge template (closure batch 36, item 20)
//
// The proven bridge/shim sources from the Tasks app are embedded
// in yevc and re-parameterised per project: package id (Java
// package, JNI symbol prefix, provider authorities, notification
// action), display name (notification title, share subject,
// accessibility host label), deep-link scheme, keystore alias,
// state file and notification routes/labels. Nothing in the
// generated template names com.yev.tasks or the Tasks app.
// ---------------------------------------------------------------------

const BRIDGE_C_TEMPLATE: &str = include_str!("../android/yev_android_bridge.c");
const BRIDGE_LOGIC_TEMPLATE: &str = include_str!("../android/yev_android_logic.h");
const SHIM_JAVA_TEMPLATES: [(&str, &str); 9] = [
    (
        "YevActivity.java",
        include_str!("../android/java/com/yev/tasks/YevActivity.java"),
    ),
    (
        "YevLauncher.java",
        include_str!("../android/java/com/yev/tasks/YevLauncher.java"),
    ),
    (
        "YevA11yTree.java",
        include_str!("../android/java/com/yev/tasks/YevA11yTree.java"),
    ),
    (
        "YevFileProvider.java",
        include_str!("../android/java/com/yev/tasks/YevFileProvider.java"),
    ),
    (
        "YevHardwareSessions.java",
        include_str!("../android/java/com/yev/tasks/YevHardwareSessions.java"),
    ),
    (
        "YevSessionPolicy.java",
        include_str!("../android/java/com/yev/tasks/YevSessionPolicy.java"),
    ),
    (
        "YevImeDiff.java",
        include_str!("../android/java/com/yev/tasks/YevImeDiff.java"),
    ),
    (
        "YevMedia.java",
        include_str!("../android/java/com/yev/tasks/YevMedia.java"),
    ),
    (
        "YevShareProvider.java",
        include_str!("../android/java/com/yev/tasks/YevShareProvider.java"),
    ),
];

/// JNI name mangling for a package id: `_` -> `_1`, `.` -> `_`.
fn jni_escape_package(app_id: &str) -> String {
    let mut out = String::new();
    for c in app_id.chars() {
        match c {
            '_' => out.push_str("_1"),
            '.' => out.push('_'),
            c => out.push(c),
        }
    }
    out
}

/// Escape a display name for a C or Java string literal (UTF-8
/// bytes are kept as-is; both compilers read UTF-8 sources).
fn c_java_escape(s: &str) -> String {
    let mut out = String::new();
    for c in s.chars() {
        match c {
            '\\' => out.push_str("\\\\"),
            '"' => out.push_str("\\\""),
            '\n' | '\r' => out.push(' '),
            c if (c as u32) < 0x20 => {}
            c => out.push(c),
        }
    }
    out
}

/// Entry file name safe to splice into the template's
/// C/Java comments (closure58-d): the raw file name was
/// substituted for `yev_tasks.yev`, which occurs only
/// inside comments, so an entry named e.g.
/// a newline broke out of the shim's `//` line comment
/// (YevActivity OS-settings note) and the rest of the
/// name became Java code. Control characters (and, for
/// defence in depth, comment terminators) become `_`;
/// ordinary names (spaces, Arabic) pass through.
fn template_entry_name(entry: &str) -> String {
    let raw = Path::new(entry)
        .file_name()
        .map(|n| n.to_string_lossy().to_string())
        .unwrap_or_else(|| "main.yev".to_string());
    let mut out = String::with_capacity(raw.len());
    let mut chars = raw.chars().peekable();
    while let Some(c) = chars.next() {
        if c == '*' && chars.peek() == Some(&'/') {
            out.push_str("_/");
            chars.next();
        } else if (c as u32) < 0x20 || c == '\u{7f}' {
            out.push('_');
        } else {
            out.push(c);
        }
    }
    if out.is_empty() {
        "main.yev".to_string()
    } else {
        out
    }
}

/// Re-parameterise one embedded bridge/shim source for `cfg`.
fn android_template_source(cfg: &MobileConfig, source: &str) -> String {
    let app_id = cfg.app_id();
    let scheme = android_scheme(cfg);
    let entry_name = template_entry_name(&cfg.entry);
    source
        .replace(
            "Java_com_yev_tasks_",
            &format!("Java_{}_", jni_escape_package(app_id)),
        )
        .replace("com/yev/tasks", &app_id.replace('.', "/"))
        .replace("com.yev.tasks", app_id)
        .replace("yevtasks://app", &format!("{scheme}://app"))
        .replace("yev_tasks_backup", &format!("{scheme}_backup"))
        .replace("yev_tasks_state.txt", "yev_state.txt")
        // closure60-d: the SAF export default file name
        // was the Tasks name in every generated app
        // (عاداتي/حساباتي exported "yev-tasks.txt").
        .replace("yev-tasks.txt", &format!("{scheme}.txt"))
        .replace("yev_tasks.yev", &entry_name)
        .replace("\"/tasks/open\"", "\"/open\"")
        .replace("\"/tasks/done\"", "\"/done\"")
        .replace("\"/tasks\"", "\"/\"")
        .replace("إشعارات التذكير مفعّلة", "Notifications are on")
        .replace("المتبقية", "Open")
        .replace("المنجزة", "Done")
        .replace("مشاركة المهام", "Share")
        .replace("مشاركة ملف", "Share file")
        .replace("مهامي", &c_java_escape(&cfg.display_name))
}

pub struct AndroidTemplateFile {
    /// Path relative to the project root, `/`-separated.
    pub rel: String,
    pub content: Vec<u8>,
}

/// Every generated Android file for this project: manifest,
/// bridge C + logic header, Java shim under the app's own
/// package, and resources (app name + icon). `icon_png` is the
/// `[mobile] icon` PNG bytes when declared; otherwise a vector
/// icon in the app's colour is generated.
pub fn android_template_files(
    cfg: &MobileConfig,
    version_code: u32,
    version_name: &str,
    icon_png: Option<&[u8]>,
) -> Vec<AndroidTemplateFile> {
    let mut files = Vec::new();
    let mut push = |rel: String, content: Vec<u8>| {
        files.push(AndroidTemplateFile { rel, content });
    };
    push(
        "android/AndroidManifest.xml".to_string(),
        android_manifest_version(cfg, version_code, version_name).into_bytes(),
    );
    push(
        "android/yev_android_bridge.c".to_string(),
        android_template_source(cfg, BRIDGE_C_TEMPLATE).into_bytes(),
    );
    push(
        "android/yev_android_logic.h".to_string(),
        android_template_source(cfg, BRIDGE_LOGIC_TEMPLATE).into_bytes(),
    );
    let package_path = cfg.app_id().replace('.', "/");
    for (name, source) in SHIM_JAVA_TEMPLATES {
        push(
            format!("android/java/{package_path}/{name}"),
            android_template_source(cfg, source).into_bytes(),
        );
    }
    // closure55-d: formatted="false" + quoted-when-needed
    // value; see android_string_value.
    let strings = format!(
        "<?xml version=\"1.0\" encoding=\"utf-8\"?>\n<resources>\n    <string name=\"app_name\" formatted=\"false\">{}</string>\n</resources>\n",
        android_string_value(&cfg.display_name)
    );
    push(
        "android/res/values/strings.xml".to_string(),
        strings.clone().into_bytes(),
    );
    push(
        "android/res/values-ar/strings.xml".to_string(),
        strings.into_bytes(),
    );
    // closure59-d: the manifest theme was the fixed
    // dark Theme.Material.NoActionBar, so the starting
    // window and the launcher crash dialog were dark
    // even in system light mode (and a system theme
    // flip while running could never restyle them).
    // A values/values-night pair lets the platform
    // pick the matching parent for the current uiMode;
    // YEV's own canvas follows the OS_SYSTEM_DARK bit.
    push(
        "android/res/values/themes.xml".to_string(),
        "<?xml version=\"1.0\" encoding=\"utf-8\"?>\n<resources>\n    <style name=\"YevTheme\" parent=\"@android:style/Theme.Material.Light.NoActionBar\" />\n</resources>\n"
            .to_string()
            .into_bytes(),
    );
    push(
        "android/res/values-night/themes.xml".to_string(),
        "<?xml version=\"1.0\" encoding=\"utf-8\"?>\n<resources>\n    <style name=\"YevTheme\" parent=\"@android:style/Theme.Material.NoActionBar\" />\n</resources>\n"
            .to_string()
            .into_bytes(),
    );
    // closure66-d: see the manifest note above; the
    // rules file is the template copy, byte for byte.
    push(
        "android/res/xml/data_extraction_rules.xml".to_string(),
        include_str!("../android/app/res/xml/data_extraction_rules.xml")
            .to_string()
            .into_bytes(),
    );
    match icon_png {
        Some(png) => {
            // A declared custom icon is shipped at every
            // density so no launcher falls back to a
            // generic mark; Android scales the source.
            for density in ["mdpi", "hdpi", "xhdpi", "xxhdpi", "xxxhdpi"] {
                push(
                    format!("android/res/mipmap-{density}/ic_launcher.png"),
                    png.to_vec(),
                );
            }
        }
        None => {
            // Generated identity icon: adaptive vector
            // background+foreground for API 26+, a layer
            // list for older launchers, and legacy PNGs
            // at every density — all carrying this app's
            // own motif and colours.
            let identity = icon_identity(cfg);
            push(
                "android/res/drawable/ic_launcher_background.xml".to_string(),
                icon_background_vector(&identity).into_bytes(),
            );
            push(
                "android/res/drawable/ic_launcher_foreground.xml".to_string(),
                icon_foreground_vector(&identity).into_bytes(),
            );
            push(
                "android/res/mipmap-anydpi-v26/ic_launcher.xml".to_string(),
                "<?xml version=\"1.0\" encoding=\"utf-8\"?>\n<adaptive-icon xmlns:android=\"http://schemas.android.com/apk/res/android\">\n    <background android:drawable=\"@drawable/ic_launcher_background\" />\n    <foreground android:drawable=\"@drawable/ic_launcher_foreground\" />\n</adaptive-icon>\n"
                    .to_string()
                    .into_bytes(),
            );
            push(
                "android/res/mipmap-anydpi/ic_launcher.xml".to_string(),
                "<?xml version=\"1.0\" encoding=\"utf-8\"?>\n<layer-list xmlns:android=\"http://schemas.android.com/apk/res/android\">\n    <item android:drawable=\"@drawable/ic_launcher_background\" />\n    <item android:drawable=\"@drawable/ic_launcher_foreground\" />\n</layer-list>\n"
                    .to_string()
                    .into_bytes(),
            );
            for (density, size) in [
                ("mdpi", 48),
                ("hdpi", 72),
                ("xhdpi", 96),
                ("xxhdpi", 144),
                ("xxxhdpi", 192),
            ] {
                push(
                    format!("android/res/mipmap-{density}/ic_launcher.png"),
                    icon_png_bytes(&identity, size),
                );
            }
        }
    }
    files
}

/// Read the declared `[mobile] icon` PNG, if any, with a named
/// error when it is missing or not a PNG.
fn load_icon_png(dir: &Path, cfg: &MobileConfig) -> MResult<Option<Vec<u8>>> {
    if cfg.icon.trim().is_empty() {
        return Ok(None);
    }
    let path = dir.join(cfg.icon.trim());
    let bytes = std::fs::read(&path).map_err(|e| {
        MobileError::io(format!(
            "[mobile] icon {} cannot be read: {e}",
            path.display()
        ))
    })?;
    // closure54-d: an unbounded icon file was read and
    // embedded whole into the APK; a launcher icon is
    // never megabytes.
    if bytes.len() > 8 * 1024 * 1024 {
        return Err(MobileError::refused(format!(
            "[mobile] icon {} is {} bytes; a launcher icon PNG must be at most 8 MiB",
            path.display(),
            bytes.len()
        )));
    }
    if !bytes.starts_with(b"\x89PNG\r\n\x1a\n") {
        return Err(MobileError::refused(format!(
            "[mobile] icon {} is not a PNG file; declare a PNG launcher icon or remove the icon key for a generated one",
            path.display()
        )));
    }
    Ok(Some(bytes))
}

/// The `yev_android_*` contract the bridge calls (28 functions,
/// docs/deepen10-android.md + wave 11/12 additions). An entry
/// that defines none of them gets the default template app
/// below; a partial set is a named build error.
const ANDROID_CONTRACT: [&str; 28] = [
    "yev_android_create",
    "yev_android_resize",
    "yev_android_lifecycle",
    "yev_android_touch",
    "yev_android_key",
    "yev_android_text",
    "yev_android_permission_result",
    "yev_android_deep_link",
    "yev_android_frame",
    "yev_android_state_info",
    "yev_android_os_settings",
    "yev_android_permission_state",
    "yev_android_a11y_tree",
    "yev_android_a11y_action",
    "yev_android_a11y_set_text",
    "yev_android_poll_announcement",
    "yev_android_haptic_pattern",
    "yev_android_share_text",
    "yev_android_file_result",
    "yev_android_shared_text",
    "yev_android_secure_payload",
    "yev_android_secure_restore",
    "yev_android_secure_result",
    "yev_android_sensors_wanted",
    "yev_android_sensor_capabilities",
    "yev_android_sensor_status",
    "yev_android_adapter_facts",
    "yev_android_sensor_event",
];

/// Default Android app written by `mobile init` (and injected by
/// `mobile build` into an entry with no contract functions): a
/// real, self-contained YEV app implementing the whole bridge
/// contract — accent-coloured frame, tap counter, accessibility
/// tree naming the app — with no imports, so it builds anywhere.
/// Replace its screens with your own; keep the function names.
fn default_android_contract(cfg: &MobileConfig) -> String {
    let name = c_java_escape(&cfg.display_name);
    let accent = android_icon_accent_int(cfg);
    format!(
        r##"// Android entry points called by the platform bridge
// (android/yev_android_bridge.c, generated by yevc). The app
// developer writes only YEV; keep these function names and
// signatures, and build your screens inside them. Returning 1
// asks the bridge to redraw; 0 means nothing changed.
struct YevAndroidApp {{
    w_dp: Int,
    h_dp: Int,
    density_milli: Int,
    rtl: Int,
    dark: Int,
    system_dark: Int,
    system_rtl: Int,
    taps: Int,
    events: Int,
    accent: Int
}}

fn yev_template_int_text(n: Int) -> String {{
    if n == 0 {{
        return "0";
    }}
    let digits = "0123456789";
    var out = "";
    var x = n;
    while x != 0 {{
        var d = x % 10;
        if d < 0 {{
            d = 0 - d;
        }}
        out = digits.slice(d, d + 1) + out;
        x = x / 10;
    }}
    if n < 0 {{
        out = "-" + out;
    }}
    return out;
}}

fn yev_template_escape(s: &String) -> String {{
    var out = "";
    var i = 0;
    while i < s.len() {{
        let b = s.byte_at(i);
        if b == 37 {{
            out = out + "%25";
        }} else if b == 124 {{
            out = out + "%7C";
        }} else if b == 10 {{
            out = out + "%0A";
        }} else if b == 13 {{
            out = out + "%0D";
        }} else {{
            out = out + byte_string(b);
        }}
        i = i + 1;
    }}
    return out;
}}

fn yev_android_create(state_path: &String, w_dp: Int, h_dp: Int,
                      density_milli: Int, rtl: Int,
                      system_dark: Int) -> YevAndroidApp {{
    let _path = state_path.len();
    return YevAndroidApp {{
        w_dp: w_dp,
        h_dp: h_dp,
        density_milli: density_milli,
        rtl: rtl,
        dark: system_dark,
        system_dark: system_dark,
        system_rtl: rtl,
        taps: 0,
        events: 0,
        accent: {accent}
    }};
}}

fn yev_android_resize(app: &mut YevAndroidApp, w_dp: Int,
                      h_dp: Int, density_milli: Int) -> Int {{
    app.w_dp = w_dp;
    app.h_dp = h_dp;
    if density_milli > 0 {{
        app.density_milli = density_milli;
    }}
    return 1;
}}

fn yev_android_lifecycle(app: &mut YevAndroidApp,
                         event: Int) -> Int {{
    app.events = app.events + 1;
    let _event = event;
    return 1;
}}

fn yev_android_touch(app: &mut YevAndroidApp, action: Int,
                     x_dp: Int, y_dp: Int) -> Int {{
    let _x = x_dp;
    let _y = y_dp;
    if action == 1 {{
        app.taps = app.taps + 1;
    }}
    return 1;
}}

fn yev_android_key(app: &mut YevAndroidApp, code: Int) -> Int {{
    let _code = code;
    app.events = app.events + 1;
    return 1;
}}

fn yev_android_text(app: &mut YevAndroidApp,
                    text: &String) -> Int {{
    let _len = text.len();
    app.events = app.events + 1;
    return 1;
}}

fn yev_android_permission_result(app: &mut YevAndroidApp,
                                 granted: Int) -> Int {{
    let _granted = granted;
    app.events = app.events + 1;
    return 1;
}}

fn yev_android_deep_link(app: &mut YevAndroidApp,
                         uri: &String) -> Int {{
    let _len = uri.len();
    app.events = app.events + 1;
    return 1;
}}

fn yev_android_frame(app: &mut YevAndroidApp, w_px: Int,
                     h_px: Int) -> List<Int> {{
    if w_px <= 0 || h_px <= 0 {{
        return [];
    }}
    var bg = 16448250;
    if app.dark == 1 {{
        bg = 1184274;
    }}
    let bar_h = h_px / 8 + 1;
    var side = w_px / 3;
    if h_px / 3 < side {{
        side = h_px / 3;
    }}
    if side < 1 {{
        side = 1;
    }}
    let x0 = (w_px - side) / 2;
    let y0 = (h_px - side) / 2;
    var pixels: List<Int> = [];
    var y = 0;
    while y < h_px {{
        var x = 0;
        while x < w_px {{
            var color = bg;
            if y < bar_h {{
                color = app.accent;
            }} else if x >= x0 && x < x0 + side
                && y >= y0 && y < y0 + side {{
                color = app.accent;
            }}
            pixels.push(color);
            x = x + 1;
        }}
        y = y + 1;
    }}
    return pixels;
}}

fn yev_android_state_info(app: &YevAndroidApp) -> Int {{
    return app.taps;
}}

fn yev_android_os_settings(app: &mut YevAndroidApp,
                           font_scale_milli: Int,
                           safe_l: Int, safe_t: Int,
                           safe_r: Int, safe_b: Int,
                           os_bits: Int) -> Int {{
    let _font = font_scale_milli;
    let _insets = safe_l + safe_t + safe_r + safe_b;
    // closure59-d: follow a genuine system dark/RTL
    // change while running (bits 64/128); apply only
    // on change so routine pushes keep the app's
    // current choice.
    let sys_dark = if (os_bits & 64) != 0 {{ 1 }} else {{ 0 }};
    if sys_dark != app.system_dark {{
        app.system_dark = sys_dark;
        app.dark = sys_dark;
    }}
    let sys_rtl = if (os_bits & 128) != 0 {{ 1 }} else {{ 0 }};
    if sys_rtl != app.system_rtl {{
        app.system_rtl = sys_rtl;
        app.rtl = sys_rtl;
    }}
    app.events = app.events + 1;
    return 1;
}}

fn yev_android_permission_state(app: &mut YevAndroidApp,
                                granted: Int) -> Int {{
    let _granted = granted;
    return 0;
}}

fn yev_android_a11y_tree(app: &mut YevAndroidApp) -> String {{
    let name = yev_template_escape(&"{name}");
    var w = app.w_dp;
    var h = app.h_dp;
    if w <= 0 {{
        w = 360;
    }}
    if h <= 0 {{
        h = 640;
    }}
    var out = "0|-1|0|15|" + name + "|||1|0|0|";
    out = out + yev_template_int_text(w) + "|";
    out = out + yev_template_int_text(h) + "|0|0\n";
    out = out + "1|0|1|1|taps " + yev_template_int_text(app.taps);
    out = out + "|||1|0|0|" + yev_template_int_text(w) + "|";
    out = out + yev_template_int_text(h) + "|0|0\n";
    return out;
}}

fn yev_android_a11y_action(app: &mut YevAndroidApp, index: Int,
                           action: Int) -> Int {{
    let _action = action;
    if index == 0 || index == 1 {{
        app.taps = app.taps + 1;
        return 1;
    }}
    return 0 - 1;
}}

fn yev_android_a11y_set_text(app: &mut YevAndroidApp,
                             index: Int,
                             text: &String) -> Int {{
    let _index = index;
    let _len = text.len();
    let _events = app.events;
    return 0 - 1;
}}

fn yev_android_poll_announcement(app: &mut YevAndroidApp)
    -> String {{
    let _taps = app.taps;
    return "";
}}

fn yev_android_haptic_pattern(app: &YevAndroidApp) -> Int {{
    let _taps = app.taps;
    return 0;
}}

fn yev_android_share_text(app: &YevAndroidApp) -> String {{
    let _taps = app.taps;
    return "{name}\n";
}}

fn yev_android_file_result(app: &mut YevAndroidApp, op: Int,
                           outcome: Int,
                           text: &String) -> Int {{
    let _op = op;
    let _outcome = outcome;
    let _len = text.len();
    app.events = app.events + 1;
    return 1;
}}

fn yev_android_shared_text(app: &mut YevAndroidApp,
                           text: &String) -> Int {{
    let _len = text.len();
    app.events = app.events + 1;
    return 1;
}}

fn yev_android_secure_payload(app: &YevAndroidApp) -> String {{
    let _taps = app.taps;
    return "";
}}

fn yev_android_secure_restore(app: &mut YevAndroidApp,
                              payload: &String) -> Int {{
    let _len = payload.len();
    app.events = app.events + 1;
    return 1;
}}

fn yev_android_secure_result(app: &mut YevAndroidApp, op: Int,
                             outcome: Int) -> Int {{
    let _op = op;
    let _outcome = outcome;
    app.events = app.events + 1;
    return 1;
}}

fn yev_android_sensors_wanted(app: &YevAndroidApp) -> Int {{
    let _taps = app.taps;
    return 0;
}}

fn yev_android_sensor_capabilities(app: &mut YevAndroidApp,
                                   mask: Int) -> Int {{
    let _mask = mask;
    let _taps = app.taps;
    return 0;
}}

fn yev_android_sensor_status(app: &mut YevAndroidApp,
                             sensor_type: Int,
                             outcome: Int) -> Int {{
    let _type = sensor_type;
    let _outcome = outcome;
    let _taps = app.taps;
    return 0;
}}

fn yev_android_adapter_facts(app: &mut YevAndroidApp, facts: Int,
                             gles_milli: Int, sdk: Int) -> Int {{
    let _facts = facts;
    let _gles = gles_milli;
    let _sdk = sdk;
    let _taps = app.taps;
    return 0;
}}

fn yev_android_sensor_event(app: &mut YevAndroidApp,
                            sensor_type: Int,
                            x_milli: Int, y_milli: Int,
                            z_milli: Int,
                            accuracy: Int) -> Int {{
    let _type = sensor_type;
    let _values = x_milli + y_milli + z_milli + accuracy;
    let _taps = app.taps;
    return 0;
}}
"##
    )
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
    // closure62-d: distinct permissions can share one
    // usage key (body_sensors + activity_recognition
    // both NSMotionUsageDescription, location +
    // location_approximate both
    // NSLocationWhenInUseUsageDescription); emitting
    // the key twice made a plist dict with a duplicate
    // key, where one reason silently won. Emit each
    // key once, joining the distinct reasons.
    let mut usage: Vec<(&'static str, String)> = Vec::new();
    for perm in dedup_permissions(cfg) {
        if let Some(info) = permission_info(&perm.name) {
            if let Some(usage_key) = info.ios_usage_key {
                let reason = perm.reason.trim();
                match usage.iter_mut().find(|(k, _)| *k == usage_key) {
                    Some((_, joined)) => {
                        if !reason.is_empty() && !joined.contains(reason) {
                            if !joined.is_empty() {
                                joined.push(' ');
                            }
                            joined.push_str(reason);
                        }
                    }
                    None => usage.push((usage_key, reason.to_string())),
                }
            }
        }
    }
    for (usage_key, reason) in &usage {
        entry(usage_key, reason);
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
    // closure62-d: distinct declarations can map to one
    // Apple type (email + account_email, photos +
    // videos); emitting it twice produced duplicate
    // collected-data entries. Merge by Apple type,
    // OR-ing linked/tracking so a merge never
    // under-declares.
    let mut merged: Vec<(&'static str, bool, bool)> = Vec::new();
    for data in &cfg.data {
        let Some(apple_type) = apple_data_type(&data.name) else {
            out.push_str(&format!(
                "        <!-- {}: no NSPrivacyCollectedDataType mapping; declare it manually in the App Store privacy questionnaire -->\n",
                xml_comment(&data.name)
            ));
            continue;
        };
        let (_, linked, _shared, data_tracking) = data_flags(&data.declaration);
        match merged.iter_mut().find(|(t, _, _)| *t == apple_type) {
            Some((_, m_linked, m_tracking)) => {
                *m_linked |= linked == Some(true);
                *m_tracking |= data_tracking == Some(true);
            }
            None => merged.push((
                apple_type,
                linked == Some(true),
                data_tracking == Some(true),
            )),
        }
    }
    for (apple_type, linked, data_tracking) in merged {
        out.push_str("        <dict>\n");
        out.push_str(&format!(
            "            <key>NSPrivacyCollectedDataType</key>\n            <string>{apple_type}</string>\n"
        ));
        out.push_str(&format!(
            "            <key>NSPrivacyCollectedDataTypeLinked</key>\n            <{}/>\n",
            if linked { "true" } else { "false" }
        ));
        out.push_str(&format!(
            "            <key>NSPrivacyCollectedDataTypeTracking</key>\n            <{}/>\n",
            if data_tracking { "true" } else { "false" }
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

fn write_bytes(path: &Path, content: &[u8]) -> MResult<()> {
    if let Some(parent) = path.parent() {
        std::fs::create_dir_all(parent)
            .map_err(|e| MobileError::io(format!("cannot create {}: {e}", parent.display())))?;
    }
    std::fs::write(path, content)
        .map_err(|e| MobileError::io(format!("cannot write {}: {e}", path.display())))
}

/// Generate the whole general Android template into the project
/// (manifest, bridge, Java shim, resources) from yev.toml only.
fn generate_android(dir: &Path, cfg: &MobileConfig) -> MResult<Vec<String>> {
    ensure_generatable(cfg, "android")?;
    let icon_png = load_icon_png(dir, cfg)?;
    let files = android_template_files(cfg, 1, &cfg.version, icon_png.as_deref());
    let mut written = Vec::new();
    for file in &files {
        write_bytes(&dir.join(&file.rel), &file.content)?;
        written.push(file.rel.clone());
    }
    Ok(written)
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

// closure50-d: both collectors below recursed through
// path.is_dir(), which follows symlinks, with no depth
// bound: a symlinked directory cycle in a project (or a
// generated tree) hung the build forever / overflowed
// the stack. Symlinked directories are not descended
// into (their targets are scanned where they really
// live), and depth is capped like find_files already was.
fn is_real_dir(path: &Path) -> bool {
    std::fs::symlink_metadata(path)
        .map(|meta| meta.file_type().is_dir())
        .unwrap_or(false)
}

fn collect_source_files(dir: &Path, out: &mut Vec<PathBuf>) {
    collect_source_files_depth(dir, 32, out);
}

fn collect_source_files_depth(dir: &Path, depth: usize, out: &mut Vec<PathBuf>) {
    if depth == 0 {
        return;
    }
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
        if is_real_dir(&path) {
            if !matches!(name.as_str(), ".git" | "build" | "target" | "mobile") {
                collect_source_files_depth(&path, depth - 1, out);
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
                "invalid applicationId `{}` (at least two dot-separated segments, each starting with a letter, letters/digits/underscores only, no Java reserved word as a segment)",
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
    // closure54-d: target_android was never checked;
    // an invalid or below-min target passed `mobile
    // check` and only failed (or silently defaulted)
    // at generation/build time.
    if cfg.has_platform("android") {
        if let Some(raw) = &cfg.target_android {
            match raw.trim().parse::<u32>() {
                Ok(v) if (21..=35).contains(&v) => {
                    if v < cfg.min_android_sdk() {
                        push(
                            "error",
                            "invalid-target-android",
                            format!(
                                "target_android = {v} is below min_android = {}",
                                cfg.min_android_sdk()
                            ),
                        );
                    }
                }
                _ => push(
                    "error",
                    "invalid-target-android",
                    format!("target_android `{raw}` is not a supported Android API level (21-35)"),
                ),
            }
        }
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
        Some(_) => {
            if let Some(error) = min_ios_error(cfg) {
                push("error", "invalid-min-ios", error);
            }
        }
    }
    // closure68-d: display name / icon colour were
    // never checked here either (see the helpers
    // above ensure_generatable).
    if let Some(error) = display_name_error(cfg) {
        push("error", "invalid-display-name", error);
    }
    if cfg.has_platform("android") {
        if let Some(error) = icon_color_error(cfg) {
            push("error", "invalid-icon-color", error);
        }
    }

    // Permissions: known, reasoned, not duplicated.
    // closure68-d: reasoned duplicates merged at parse
    // time (aliases included) are recorded on the
    // config; warn here, where the developer looks.
    for name in &cfg.duplicate_permissions {
        push(
            "warning",
            "duplicate-permission",
            format!(
                "permission `{name}` is declared with a reason more than once; the later reason wins"
            ),
        );
    }
    let mut seen = BTreeSet::new();
    for perm in &cfg.permissions {
        // closure68-d: keyed on the raw name, so two
        // aliases of one permission ("mic" +
        // "microphone") drew no duplicate warning even
        // though generation dedupes them into one
        // declaration (closure61-d) -- the second
        // reason silently never reaches the manifest.
        if !seen.insert(normalize_permission(&perm.name)) {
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
                // closure66-d: a stale generated manifest
                // with allowBackup="false" but no
                // dataExtractionRules still allows
                // device-to-device transfer on Android
                // 12+ (some manufacturers).
                if text.contains("allowBackup=\"false\"") && !text.contains("dataExtractionRules") {
                    push("warning",
                        "backup-rules-missing",
                        "android/AndroidManifest.xml sets allowBackup=\"false\" without dataExtractionRules; device-to-device transfer can still copy app data on Android 12+ -- run `yevc mobile android <dir>`".to_string(),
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
    // Part of the init report shape returned to the
    // CLI; the current printer shows display_name/id.
    #[allow(dead_code)]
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
            "invalid id `{}`: use reverse-DNS like com.example.app (at least two segments, each starting with a letter, letters/digits/underscores only, no Java reserved word as a segment, so it is valid as both applicationId and BundleIdentifier)",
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
    // closure68-d: init scaffolded min_ios verbatim
    // with no format check, so `--min-ios banana`
    // wrote a project generation then refused (now)
    // or an invalid plist (before). Refuse at init,
    // like min_android above.
    {
        let parts: Vec<&str> = options.min_ios.trim().split('.').collect();
        let valid = (1..=2).contains(&parts.len())
            && parts
                .iter()
                .all(|p| !p.is_empty() && p.chars().all(|c| c.is_ascii_digit()));
        if !valid {
            return Err(MobileError::io("min_ios must be a version like \"15.0\""));
        }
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

    check_background_location(permissions.iter().map(|p| p.name.as_str()))?;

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
        icon: String::new(),
        icon_color: String::new(),
        icon_color2: String::new(),
        icon_style: String::new(),
        permissions: permissions.clone(),
        duplicate_permissions: Vec::new(),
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
        "[package]\nname = \"{}\"\nversion = \"0.1.0\"\nentry = \"src/main.yev\"\n\n[dependencies]\n\n[mobile]\nname = \"{}\"\nid = \"{}\"\napplication_id = \"{}\"\nbundle_id = \"{}\"\nplatforms = [{}]\nmin_android = {}\ntarget_android = 34\nmin_ios = \"{}\"\nicon_color = \"{}\"\nicon_color2 = \"{}\"\nicon_style = \"{}\"\n# icon = \"assets/icon.png\"  # optional PNG launcher icon;\n# without it an adaptive icon in this app identity is generated.\n# Build a signed APK/AAB with: yevc mobile build <dir>\n\n# Every permission needs a user-facing reason. `yevc mobile check`\n# refuses a permission without one, and the platform files are\n# generated from this list only.\n[mobile.permissions]\n",
        toml_escape(&package_name),
        toml_escape(display_name),
        toml_escape(&options.id),
        toml_escape(&options.id),
        toml_escape(&options.id),
        platforms_toml,
        options.min_android,
        toml_escape(&options.min_ios),
        icon_identity(&cfg).color,
        icon_identity(&cfg).color2,
        icon_identity(&cfg).style,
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
        "// {} — YEV mobile app entry point.\n// Network calls must use https://; keep credentials in a\n// credential store, never in source. `yevc mobile check`\n// enforces both. Build the Android app with one command:\n//   yevc mobile build <this directory>\nfn main() -> Int {{\n    println(\"Hello, {}\");\n    return 0;\n}}\n\n{}",
        display_name.replace('\n', " "),
        display_name.replace(['"', '\\', '\n'], " "),
        default_android_contract(&cfg)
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
        for file in android_template_files(&cfg, 1, &cfg.version, None) {
            let path = dir.join(&file.rel);
            if path.exists() {
                report.kept.push(file.rel);
            } else {
                write_bytes(&path, &file.content)?;
                report.created.push(file.rel);
            }
        }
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
    // Part of the release report shape; the SBOM path
    // is also embedded in `text`/`json` today.
    #[allow(dead_code)]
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
                "built APK (run `yevc mobile build <dir>`; it builds and signs the APK itself given the Android SDK/NDK/JDK and your release keystore)"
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
                "built AAB (run `yevc mobile build <dir>`; it builds the AAB via bundletool when bundletool is present — set BUNDLETOOL_JAR if it is not found)"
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
// `mobile build`: signed APK/AAB built by yevc itself
// (closure batch 36, item 19 — port of the proven
// scripts/build_android_app.py pipeline into mobile_tools.rs)
// ---------------------------------------------------------------------

// Minimal ZIP writer/reader + DEFLATE inflate: yevc has no
// dependencies, and the build must append classes.dex/libyev.so
// to the aapt2 APK, read the proto-format APK back for the AAB,
// and list/hash APK entries for the SBOM. Written entries are
// stored (uncompressed) with fixed 1980 timestamps, so builds
// are byte-reproducible; the manifest declares
// extractNativeLibs=true so stored .so files load everywhere.

fn crc32(data: &[u8]) -> u32 {
    let mut table = [0u32; 256];
    for (i, slot) in table.iter_mut().enumerate() {
        let mut c = i as u32;
        for _ in 0..8 {
            c = if c & 1 != 0 {
                0xEDB88320 ^ (c >> 1)
            } else {
                c >> 1
            };
        }
        *slot = c;
    }
    let mut crc = 0xFFFF_FFFFu32;
    for &byte in data {
        crc = table[((crc ^ u32::from(byte)) & 0xFF) as usize] ^ (crc >> 8);
    }
    crc ^ 0xFFFF_FFFF
}

fn zip_write_stored(entries: &[(String, Vec<u8>)]) -> Vec<u8> {
    let mut out = Vec::new();
    let mut central = Vec::new();
    for (name, data) in entries {
        let offset = out.len() as u32;
        let crc = crc32(data);
        let size = data.len() as u32;
        let name_bytes = name.as_bytes();
        // Local file header, fixed DOS date 1980-01-01.
        out.extend_from_slice(&0x0403_4b50u32.to_le_bytes());
        out.extend_from_slice(&20u16.to_le_bytes()); // version needed
        out.extend_from_slice(&0x0800u16.to_le_bytes()); // UTF-8 names
        out.extend_from_slice(&0u16.to_le_bytes()); // stored
        out.extend_from_slice(&0u16.to_le_bytes()); // time
        out.extend_from_slice(&0x0021u16.to_le_bytes()); // 1980-01-01
        out.extend_from_slice(&crc.to_le_bytes());
        out.extend_from_slice(&size.to_le_bytes());
        out.extend_from_slice(&size.to_le_bytes());
        out.extend_from_slice(&(name_bytes.len() as u16).to_le_bytes());
        out.extend_from_slice(&0u16.to_le_bytes()); // extra
        out.extend_from_slice(name_bytes);
        out.extend_from_slice(data);
        // Central directory header.
        central.extend_from_slice(&0x0201_4b50u32.to_le_bytes());
        central.extend_from_slice(&20u16.to_le_bytes()); // version made by
        central.extend_from_slice(&20u16.to_le_bytes()); // version needed
        central.extend_from_slice(&0x0800u16.to_le_bytes());
        central.extend_from_slice(&0u16.to_le_bytes());
        central.extend_from_slice(&0u16.to_le_bytes());
        central.extend_from_slice(&0x0021u16.to_le_bytes());
        central.extend_from_slice(&crc.to_le_bytes());
        central.extend_from_slice(&size.to_le_bytes());
        central.extend_from_slice(&size.to_le_bytes());
        central.extend_from_slice(&(name_bytes.len() as u16).to_le_bytes());
        central.extend_from_slice(&0u16.to_le_bytes()); // extra
        central.extend_from_slice(&0u16.to_le_bytes()); // comment
        central.extend_from_slice(&0u16.to_le_bytes()); // disk
        central.extend_from_slice(&0u16.to_le_bytes()); // internal attrs
        central.extend_from_slice(&(0o644u32 << 16).to_le_bytes());
        central.extend_from_slice(&offset.to_le_bytes());
        central.extend_from_slice(name_bytes);
    }
    let central_offset = out.len() as u32;
    out.extend_from_slice(&central);
    out.extend_from_slice(&0x0605_4b50u32.to_le_bytes());
    out.extend_from_slice(&0u16.to_le_bytes());
    out.extend_from_slice(&0u16.to_le_bytes());
    out.extend_from_slice(&(entries.len() as u16).to_le_bytes());
    out.extend_from_slice(&(entries.len() as u16).to_le_bytes());
    out.extend_from_slice(&(central.len() as u32).to_le_bytes());
    out.extend_from_slice(&central_offset.to_le_bytes());
    out.extend_from_slice(&0u16.to_le_bytes()); // comment
    out
}

struct BitReader<'a> {
    data: &'a [u8],
    pos: usize,
    bit: u32,
}

impl BitReader<'_> {
    fn bits(&mut self, count: u32) -> Result<u32, String> {
        let mut value = 0u32;
        for i in 0..count {
            let byte = *self.data.get(self.pos).ok_or("deflate stream ends early")?;
            value |= u32::from((byte >> self.bit) & 1) << i;
            self.bit += 1;
            if self.bit == 8 {
                self.bit = 0;
                self.pos += 1;
            }
        }
        Ok(value)
    }
    fn align_byte(&mut self) {
        if self.bit != 0 {
            self.bit = 0;
            self.pos += 1;
        }
    }
}

/// Canonical Huffman decoder built from code lengths.
struct Huffman {
    /// (code, length, symbol) sorted by (length, code).
    entries: Vec<(u32, u32, u16)>,
    max_len: u32,
}

impl Huffman {
    fn new(lengths: &[u8]) -> Result<Huffman, String> {
        let max_len = u32::from(*lengths.iter().max().unwrap_or(&0));
        if max_len == 0 || max_len > 15 {
            return Err("invalid deflate Huffman code lengths".to_string());
        }
        let mut bl_count = [0u32; 16];
        for &len in lengths {
            if len > 0 {
                bl_count[len as usize] += 1;
            }
        }
        let mut next_code = [0u32; 16];
        let mut code = 0u32;
        for len in 1..16 {
            code = (code + bl_count[len - 1]) << 1;
            next_code[len] = code;
        }
        let mut entries = Vec::new();
        for (symbol, &len) in lengths.iter().enumerate() {
            if len > 0 {
                let len = u32::from(len);
                entries.push((next_code[len as usize], len, symbol as u16));
                next_code[len as usize] += 1;
            }
        }
        entries.sort_by_key(|&(code, len, _)| (len, code));
        Ok(Huffman { entries, max_len })
    }
    fn decode(&self, reader: &mut BitReader) -> Result<u16, String> {
        let mut code = 0u32;
        for len in 1..=self.max_len {
            code = (code << 1) | reader.bits(1)?;
            for &(entry_code, entry_len, symbol) in &self.entries {
                if entry_len == len && entry_code == code {
                    return Ok(symbol);
                }
            }
        }
        Err("invalid deflate Huffman code".to_string())
    }
}

/// RFC 1951 DEFLATE decompression (stored, fixed and dynamic
/// Huffman blocks), enough to read aapt2/bundletool output.
fn inflate(data: &[u8], expected_len: usize) -> Result<Vec<u8>, String> {
    const LENGTH_BASE: [usize; 29] = [
        3, 4, 5, 6, 7, 8, 9, 10, 11, 13, 15, 17, 19, 23, 27, 31, 35, 43, 51, 59, 67, 83, 99, 115,
        131, 163, 195, 227, 258,
    ];
    const LENGTH_EXTRA: [u32; 29] = [
        0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 1, 1, 2, 2, 2, 2, 3, 3, 3, 3, 4, 4, 4, 4, 5, 5, 5, 5, 0,
    ];
    const DIST_BASE: [usize; 30] = [
        1, 2, 3, 4, 5, 7, 9, 13, 17, 25, 33, 49, 65, 97, 129, 193, 257, 385, 513, 769, 1025, 1537,
        2049, 3073, 4097, 6145, 8193, 12289, 16385, 24577,
    ];
    const DIST_EXTRA: [u32; 30] = [
        0, 0, 0, 0, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5, 6, 6, 7, 7, 8, 8, 9, 9, 10, 10, 11, 11, 12, 12,
        13, 13,
    ];
    let mut reader = BitReader {
        data,
        pos: 0,
        bit: 0,
    };
    // closure54-d: expected_len comes from the zip
    // central directory; with_capacity on it let a
    // corrupt/hostile archive force a multi-GB
    // allocation, and output grew past expected before
    // the final length check (decompression bomb).
    let mut out: Vec<u8> = Vec::with_capacity(expected_len.min(1 << 20));
    loop {
        let last = reader.bits(1)? == 1;
        match reader.bits(2)? {
            0 => {
                reader.align_byte();
                let len_bytes = data
                    .get(reader.pos..reader.pos + 4)
                    .ok_or("deflate stored block ends early")?;
                let len = usize::from(u16::from_le_bytes([len_bytes[0], len_bytes[1]]));
                let nlen = usize::from(u16::from_le_bytes([len_bytes[2], len_bytes[3]]));
                if len != (!nlen & 0xFFFF) {
                    return Err("deflate stored block length check failed".to_string());
                }
                reader.pos += 4;
                let chunk = data
                    .get(reader.pos..reader.pos + len)
                    .ok_or("deflate stored block ends early")?;
                if out.len() + chunk.len() > expected_len {
                    return Err("deflate output exceeds expected length".to_string());
                }
                out.extend_from_slice(chunk);
                reader.pos += len;
            }
            block_type @ (1 | 2) => {
                let (literal, distance) = if block_type == 1 {
                    let mut lit_lengths = [0u8; 288];
                    for (i, slot) in lit_lengths.iter_mut().enumerate() {
                        *slot = match i {
                            0..=143 => 8,
                            144..=255 => 9,
                            256..=279 => 7,
                            _ => 8,
                        };
                    }
                    (Huffman::new(&lit_lengths)?, Huffman::new(&[5u8; 30])?)
                } else {
                    let hlit = reader.bits(5)? as usize + 257;
                    let hdist = reader.bits(5)? as usize + 1;
                    let hclen = reader.bits(4)? as usize + 4;
                    const ORDER: [usize; 19] = [
                        16, 17, 18, 0, 8, 7, 9, 6, 10, 5, 11, 4, 12, 3, 13, 2, 14, 1, 15,
                    ];
                    let mut code_lengths = [0u8; 19];
                    for &index in ORDER.iter().take(hclen) {
                        code_lengths[index] = reader.bits(3)? as u8;
                    }
                    let code_huffman = Huffman::new(&code_lengths)?;
                    let mut lengths = vec![0u8; hlit + hdist];
                    let mut i = 0;
                    while i < lengths.len() {
                        match code_huffman.decode(&mut reader)? {
                            symbol @ 0..=15 => {
                                lengths[i] = symbol as u8;
                                i += 1;
                            }
                            16 => {
                                if i == 0 {
                                    return Err("deflate repeat with no previous length".into());
                                }
                                let previous = lengths[i - 1];
                                let repeat = reader.bits(2)? as usize + 3;
                                for _ in 0..repeat {
                                    if i >= lengths.len() {
                                        return Err("deflate code lengths overflow".into());
                                    }
                                    lengths[i] = previous;
                                    i += 1;
                                }
                            }
                            17 => {
                                let repeat = reader.bits(3)? as usize + 3;
                                i += repeat;
                                if i > lengths.len() {
                                    return Err("deflate code lengths overflow".into());
                                }
                            }
                            18 => {
                                let repeat = reader.bits(7)? as usize + 11;
                                i += repeat;
                                if i > lengths.len() {
                                    return Err("deflate code lengths overflow".into());
                                }
                            }
                            _ => return Err("invalid deflate code-length symbol".into()),
                        }
                    }
                    (
                        Huffman::new(&lengths[..hlit])?,
                        Huffman::new(&lengths[hlit..])?,
                    )
                };
                loop {
                    let symbol = literal.decode(&mut reader)?;
                    match symbol {
                        0..=255 => {
                            if out.len() >= expected_len {
                                return Err("deflate output exceeds expected length".into());
                            }
                            out.push(symbol as u8);
                        }
                        256 => break,
                        257..=285 => {
                            let index = (symbol - 257) as usize;
                            if index >= LENGTH_BASE.len() {
                                return Err("invalid deflate length symbol".into());
                            }
                            let length =
                                LENGTH_BASE[index] + reader.bits(LENGTH_EXTRA[index])? as usize;
                            let dist_symbol = distance.decode(&mut reader)? as usize;
                            if dist_symbol >= DIST_BASE.len() {
                                return Err("invalid deflate distance symbol".into());
                            }
                            let dist = DIST_BASE[dist_symbol]
                                + reader.bits(DIST_EXTRA[dist_symbol])? as usize;
                            if dist > out.len() {
                                return Err("deflate distance reaches before output".into());
                            }
                            if out.len() + length > expected_len {
                                return Err("deflate output exceeds expected length".into());
                            }
                            let start = out.len() - dist;
                            for offset in 0..length {
                                let byte = out[start + offset];
                                out.push(byte);
                            }
                        }
                        _ => return Err("invalid deflate literal/length symbol".into()),
                    }
                }
            }
            _ => return Err("invalid deflate block type".to_string()),
        }
        if last {
            break;
        }
    }
    if out.len() != expected_len {
        return Err(format!(
            "deflate output is {} bytes, expected {expected_len}",
            out.len()
        ));
    }
    Ok(out)
}

/// Read every entry of a ZIP archive (stored or deflated),
/// verifying CRCs. Used for the aapt2 APKs and the SBOM.
fn zip_read_entries(data: &[u8]) -> Result<Vec<(String, Vec<u8>)>, String> {
    let read_u16 = |bytes: &[u8], at: usize| -> Result<u16, String> {
        bytes
            .get(at..at + 2)
            .map(|b| u16::from_le_bytes([b[0], b[1]]))
            .ok_or_else(|| "zip archive ends early".to_string())
    };
    let read_u32 = |bytes: &[u8], at: usize| -> Result<u32, String> {
        bytes
            .get(at..at + 4)
            .map(|b| u32::from_le_bytes([b[0], b[1], b[2], b[3]]))
            .ok_or_else(|| "zip archive ends early".to_string())
    };
    // End of central directory: scan the trailing comment window.
    let window = data.len().saturating_sub(65_557);
    let mut eocd = None;
    for at in (window..data.len().saturating_sub(21)).rev() {
        if read_u32(data, at)? == 0x0605_4b50 {
            eocd = Some(at);
            break;
        }
    }
    let eocd = eocd.ok_or("not a zip archive (no end-of-central-directory)")?;
    let count = usize::from(read_u16(data, eocd + 10)?);
    let mut at = read_u32(data, eocd + 16)? as usize;
    let mut entries = Vec::new();
    for _ in 0..count {
        if read_u32(data, at)? != 0x0201_4b50 {
            return Err("zip central directory is corrupt".to_string());
        }
        let method = read_u16(data, at + 10)?;
        let crc = read_u32(data, at + 16)?;
        let compressed_size = read_u32(data, at + 20)? as usize;
        let size = read_u32(data, at + 24)? as usize;
        let name_len = usize::from(read_u16(data, at + 28)?);
        let extra_len = usize::from(read_u16(data, at + 30)?);
        let comment_len = usize::from(read_u16(data, at + 32)?);
        let local_offset = read_u32(data, at + 42)? as usize;
        let name_bytes = data
            .get(at + 46..at + 46 + name_len)
            .ok_or("zip central directory ends early")?;
        let name = String::from_utf8_lossy(name_bytes).to_string();
        // closure54-d: entry names flow into file writes
        // (AAB module tree) and re-zipped APKs; a name
        // with `..` segments or an absolute path wrote
        // outside the bundle directory.
        if name.starts_with('/')
            || name.starts_with('\\')
            || name.split('/').any(|seg| seg == "..")
            || name.contains('\\')
        {
            return Err(format!("zip entry name {name:?} escapes the archive root"));
        }
        if read_u32(data, local_offset)? != 0x0403_4b50 {
            return Err(format!("zip local header for {name} is corrupt"));
        }
        let local_name_len = usize::from(read_u16(data, local_offset + 26)?);
        let local_extra_len = usize::from(read_u16(data, local_offset + 28)?);
        let data_start = local_offset + 30 + local_name_len + local_extra_len;
        let compressed = data
            .get(data_start..data_start + compressed_size)
            .ok_or("zip entry data ends early")?;
        let content = match method {
            0 => compressed.to_vec(),
            8 => inflate(compressed, size)?,
            other => return Err(format!("zip entry {name} uses unsupported method {other}")),
        };
        if content.len() != size || crc32(&content) != crc {
            return Err(format!("zip entry {name} fails its CRC/size check"));
        }
        entries.push((name, content));
        at += 46 + name_len + extra_len + comment_len;
    }
    Ok(entries)
}

// ---- Android toolchain discovery (SDK / NDK / JDK / bundletool) ----

pub struct AndroidTools {
    pub sdk: PathBuf,
    pub build_tools: PathBuf,
    pub android_jar: PathBuf,
    pub platform_api: u32,
    pub ndk: PathBuf,
    pub ndk_bin: PathBuf,
    pub sysroot_lib: PathBuf,
    pub jdk: Option<PathBuf>,
    pub java: PathBuf,
    pub javac: PathBuf,
    pub keytool: PathBuf,
    pub jarsigner: PathBuf,
    pub bundletool: Option<Vec<String>>,
}

impl AndroidTools {
    fn build_tool(&self, name: &str) -> PathBuf {
        find_executable(&self.build_tools, name).unwrap_or_else(|| self.build_tools.join(name))
    }
    fn summary(&self) -> String {
        format!(
            "Android SDK: {}\nbuild-tools: {}\nplatform: android-{} ({})\nNDK: {}\nJDK: {} (java: {})",
            self.sdk.display(),
            self.build_tools.display(),
            self.platform_api,
            self.android_jar.display(),
            self.ndk.display(),
            self.jdk
                .as_ref()
                .map(|p| p.display().to_string())
                .unwrap_or_else(|| "from PATH".to_string()),
            self.java.display()
        )
    }
}

fn find_executable(dir: &Path, name: &str) -> Option<PathBuf> {
    [
        dir.join(name),
        dir.join(format!("{name}.exe")),
        dir.join(format!("{name}.bat")),
    ]
    .into_iter()
    .find(|candidate| candidate.is_file())
}

fn on_path_path(program: &str) -> Option<PathBuf> {
    let paths = std::env::var_os("PATH")?;
    std::env::split_paths(&paths).find_map(|dir| find_executable(&dir, program))
}

fn version_key(name: &str) -> Vec<u64> {
    name.split(|c: char| !c.is_ascii_digit())
        .filter(|part| !part.is_empty())
        .map(|part| part.parse().unwrap_or(0))
        .collect()
}

/// Newest subdirectory of `parent` whose name passes `accept`.
fn newest_subdir(parent: &Path, accept: impl Fn(&str, &Path) -> bool) -> Option<PathBuf> {
    let mut candidates: Vec<(Vec<u64>, PathBuf)> = std::fs::read_dir(parent)
        .ok()?
        .filter_map(|entry| entry.ok().map(|e| e.path()))
        .filter(|path| path.is_dir())
        .filter(|path| {
            let name = path
                .file_name()
                .map(|n| n.to_string_lossy().to_string())
                .unwrap_or_default();
            accept(&name, path)
        })
        .map(|path| {
            let name = path
                .file_name()
                .map(|n| n.to_string_lossy().to_string())
                .unwrap_or_default();
            (version_key(&name), path)
        })
        .collect();
    candidates.sort();
    candidates.pop().map(|(_, path)| path)
}

fn home_dir() -> Option<PathBuf> {
    std::env::var_os("HOME")
        .map(PathBuf::from)
        .filter(|p| !p.as_os_str().is_empty())
}

/// Discover the Android toolchain, collecting *every* problem so
/// one run names all missing pieces and how to install them,
/// instead of failing one tool at a time.
fn discover_android_tools(target_sdk: u32, want_aab: bool) -> MResult<AndroidTools> {
    let mut problems: Vec<String> = Vec::new();

    // SDK root: explicit env is authoritative; otherwise the
    // conventional per-user locations.
    let sdk_env = std::env::var("ANDROID_HOME")
        .ok()
        .filter(|v| !v.trim().is_empty())
        .map(|v| ("ANDROID_HOME", v))
        .or_else(|| {
            std::env::var("ANDROID_SDK_ROOT")
                .ok()
                .filter(|v| !v.trim().is_empty())
                .map(|v| ("ANDROID_SDK_ROOT", v))
        });
    let sdk = match &sdk_env {
        Some((var, value)) => {
            let path = PathBuf::from(value);
            if path.is_dir() {
                Some(path)
            } else {
                problems.push(format!(
                    "{var}={value} is not a directory; point it at your Android SDK or unset it"
                ));
                None
            }
        }
        None => home_dir().and_then(|home| {
            [
                home.join("Android/sdk"),
                home.join("Library/Android/sdk"),
                home.join("Android/Sdk"),
            ]
            .into_iter()
            .find(|path| path.is_dir())
        }),
    };
    if sdk.is_none() && sdk_env.is_none() {
        problems.push(
            "Android SDK not found (ANDROID_HOME/ANDROID_SDK_ROOT unset, no ~/Android/sdk); install the SDK command-line tools and set ANDROID_HOME"
                .to_string(),
        );
    }

    let mut build_tools = None;
    let mut android_jar = None;
    let mut platform_api = 0;
    let mut ndk = None;
    if let Some(sdk) = &sdk {
        build_tools = newest_subdir(&sdk.join("build-tools"), |_, path| {
            ["aapt2", "zipalign", "apksigner", "d8"]
                .iter()
                .all(|tool| find_executable(path, tool).is_some())
        });
        if build_tools.is_none() {
            problems.push(format!(
                "no complete build-tools under {} (need aapt2, zipalign, apksigner, d8); install with: sdkmanager \"build-tools;34.0.0\"",
                sdk.join("build-tools").display()
            ));
        }
        // Platform: exact target API, else the closest above it.
        let mut platforms: Vec<(u32, PathBuf)> = std::fs::read_dir(sdk.join("platforms"))
            .map(|entries| {
                entries
                    .filter_map(|e| e.ok().map(|e| e.path()))
                    .filter_map(|path| {
                        let name = path.file_name()?.to_string_lossy().to_string();
                        let api: u32 = name.strip_prefix("android-")?.parse().ok()?;
                        let jar = path.join("android.jar");
                        jar.is_file().then_some((api, jar))
                    })
                    .collect()
            })
            .unwrap_or_default();
        platforms.sort();
        match platforms
            .iter()
            .find(|(api, _)| *api == target_sdk)
            .or_else(|| platforms.iter().find(|(api, _)| *api > target_sdk))
        {
            Some((api, jar)) => {
                platform_api = *api;
                android_jar = Some(jar.clone());
            }
            None => problems.push(format!(
                "no android.jar for API {target_sdk} under {} (found: {}); install with: sdkmanager \"platforms;android-{target_sdk}\"",
                sdk.join("platforms").display(),
                if platforms.is_empty() {
                    "none".to_string()
                } else {
                    platforms
                        .iter()
                        .map(|(api, _)| format!("android-{api}"))
                        .collect::<Vec<_>>()
                        .join(", ")
                }
            )),
        }
        let ndk_env = std::env::var("ANDROID_NDK_HOME")
            .ok()
            .filter(|v| !v.trim().is_empty())
            .map(|v| ("ANDROID_NDK_HOME", v))
            .or_else(|| {
                std::env::var("NDK_HOME")
                    .ok()
                    .filter(|v| !v.trim().is_empty())
                    .map(|v| ("NDK_HOME", v))
            });
        ndk = match &ndk_env {
            Some((var, value)) => {
                let path = PathBuf::from(value);
                if path.is_dir() {
                    Some(path)
                } else {
                    problems.push(format!(
                        "{var}={value} is not a directory; point it at your Android NDK or unset it"
                    ));
                    None
                }
            }
            None => newest_subdir(&sdk.join("ndk"), |_, _| true).or_else(|| {
                let bundle = sdk.join("ndk-bundle");
                bundle.is_dir().then_some(bundle)
            }),
        };
        if ndk.is_none() && ndk_env.is_none() {
            problems.push(format!(
                "Android NDK not found under {} (no ndk/<version> or ndk-bundle); install with: sdkmanager \"ndk;26.3.11579264\" or set ANDROID_NDK_HOME",
                sdk.display()
            ));
        }
    }

    let host_tag = match (std::env::consts::OS, std::env::consts::ARCH) {
        ("linux", "x86_64") => "linux-x86_64",
        ("macos", _) => "darwin-x86_64",
        ("windows", "x86_64") => "windows-x86_64",
        (os, arch) => {
            problems.push(format!(
                "no Android NDK prebuilt toolchain is known for this host ({os}/{arch}); the NDK ships linux-x86_64, darwin-x86_64 and windows-x86_64 hosts"
            ));
            ""
        }
    };
    let mut ndk_bin = None;
    let mut sysroot_lib = None;
    if let Some(ndk) = &ndk {
        if !host_tag.is_empty() {
            let prebuilt = ndk.join("toolchains/llvm/prebuilt");
            let bin = prebuilt.join(host_tag).join("bin");
            if bin.is_dir() {
                sysroot_lib = Some(prebuilt.join(host_tag).join("sysroot/usr/lib"));
                ndk_bin = Some(bin);
            } else {
                let available = std::fs::read_dir(&prebuilt)
                    .map(|entries| {
                        entries
                            .filter_map(|e| {
                                e.ok().map(|e| e.file_name().to_string_lossy().to_string())
                            })
                            .collect::<Vec<_>>()
                            .join(", ")
                    })
                    .unwrap_or_else(|_| "none".to_string());
                problems.push(format!(
                    "NDK {} has no {host_tag} host toolchain (available: {available}); install the NDK build for this machine",
                    ndk.display()
                ));
            }
        }
        for tool in ["llvm-strip", "llvm-nm"] {
            if let Some(bin) = &ndk_bin {
                if find_executable(bin, tool).is_none() {
                    problems.push(format!("NDK tool {tool} missing from {}", bin.display()));
                }
            }
        }
    }

    // JDK 17+: JAVA_HOME (authoritative when set), a per-user
    // JDK beside the SDK, the system JVM directory, then PATH.
    let java_home_env = std::env::var("JAVA_HOME")
        .ok()
        .filter(|v| !v.trim().is_empty());
    if let Some(value) = &java_home_env {
        if find_executable(&PathBuf::from(value).join("bin"), "javac").is_none() {
            problems.push(format!(
                "JAVA_HOME={value} has no bin/javac; point it at a JDK 17+ or unset it"
            ));
        }
    }
    let jdk_candidates: Vec<PathBuf> = {
        let mut list = Vec::new();
        if let Some(value) = &java_home_env {
            list.push(PathBuf::from(value));
        }
        if let Some(home) = home_dir() {
            if let Some(jdk) = newest_subdir(&home.join("Android"), |name, path| {
                name.starts_with("jdk") && find_executable(&path.join("bin"), "javac").is_some()
            }) {
                list.push(jdk);
            }
        }
        if let Some(jvm) = newest_subdir(Path::new("/usr/lib/jvm"), |_, path| {
            find_executable(&path.join("bin"), "javac").is_some()
        }) {
            list.push(jvm);
        }
        list
    };
    let jdk = jdk_candidates
        .into_iter()
        .find(|path| find_executable(&path.join("bin"), "javac").is_some());
    let jdk_tool = |name: &str| -> Option<PathBuf> {
        jdk.as_ref()
            .and_then(|home| find_executable(&home.join("bin"), name))
            .or_else(|| on_path_path(name))
    };
    let java = jdk_tool("java");
    let javac = jdk_tool("javac");
    let keytool = jdk_tool("keytool");
    let jarsigner = jdk_tool("jarsigner");
    for (name, found) in [
        ("java", &java),
        ("javac", &javac),
        ("keytool", &keytool),
        ("jarsigner", &jarsigner),
    ] {
        if found.is_none() {
            problems.push(format!(
                "JDK tool {name} not found (JAVA_HOME unset or incomplete, nothing on PATH); install JDK 17+ and set JAVA_HOME"
            ));
        }
    }
    if let Some(java) = &java {
        match Command::new(java).arg("-version").output() {
            Ok(output) => {
                let text = String::from_utf8_lossy(&output.stderr).to_string()
                    + &String::from_utf8_lossy(&output.stdout);
                let major = text.split('"').nth(1).and_then(|version| {
                    let mut parts = version.split('.');
                    let first: u32 = parts.next()?.parse().ok()?;
                    if first == 1 {
                        parts.next()?.parse().ok()
                    } else {
                        Some(first)
                    }
                });
                match major {
                    Some(major) if major >= 17 => {}
                    Some(major) => problems.push(format!(
                        "JDK at {} is version {major}; Android build-tools 34 (d8/apksigner) need JDK 17+ — install JDK 17+ and set JAVA_HOME",
                        java.display()
                    )),
                    None => problems.push(format!(
                        "could not parse the JDK version from `{} -version`; install JDK 17+ and set JAVA_HOME",
                        java.display()
                    )),
                }
            }
            Err(e) => problems.push(format!(
                "JDK java at {} cannot run: {e}; install JDK 17+ and set JAVA_HOME",
                java.display()
            )),
        }
    }

    if !problems.is_empty() {
        return Err(MobileError::io(format!(
            "Android build tools are incomplete:\n{}",
            problems
                .iter()
                .map(|p| format!("  - {p}"))
                .collect::<Vec<_>>()
                .join("\n")
        )));
    }
    Ok(AndroidTools {
        sdk: sdk.unwrap(),
        build_tools: build_tools.unwrap(),
        android_jar: android_jar.unwrap(),
        platform_api,
        ndk: ndk.unwrap(),
        ndk_bin: ndk_bin.unwrap(),
        sysroot_lib: sysroot_lib.unwrap(),
        jdk,
        java: java.unwrap(),
        javac: javac.unwrap(),
        keytool: keytool.unwrap(),
        jarsigner: jarsigner.unwrap(),
        bundletool: if want_aab {
            discover_bundletool()
        } else {
            None
        },
    })
}

/// bundletool command prefix, or None: `$BUNDLETOOL_JAR`, a
/// `bundletool` on PATH, or the Gradle-cache library jar run by
/// main class (the proven script's route).
fn discover_bundletool() -> Option<Vec<String>> {
    if let Ok(jar) = std::env::var("BUNDLETOOL_JAR") {
        if Path::new(&jar).is_file() {
            return Some(vec!["-jar".to_string(), jar]);
        }
    }
    if let Some(path) = on_path_path("bundletool") {
        return Some(vec![path.display().to_string()]);
    }
    let cache = home_dir()?.join(".gradle/caches/modules-2/files-2.1");
    let bundletool_dir = cache.join("com.android.tools.build/bundletool");
    let mut found: Vec<PathBuf> = Vec::new();
    let mut jars: Vec<PathBuf> = Vec::new();
    fn collect(dir: &Path, depth: usize, out: &mut Vec<PathBuf>) {
        if depth == 0 {
            return;
        }
        if let Ok(entries) = std::fs::read_dir(dir) {
            for entry in entries.filter_map(|e| e.ok()) {
                let path = entry.path();
                if path.is_dir() {
                    collect(&path, depth - 1, out);
                } else if path.extension().is_some_and(|ext| ext == "jar") {
                    out.push(path);
                }
            }
        }
    }
    collect(&bundletool_dir, 4, &mut found);
    found.retain(|path| {
        path.file_name()
            .map(|n| n.to_string_lossy().starts_with("bundletool-"))
            .unwrap_or(false)
    });
    found.sort();
    if found.is_empty() {
        return None;
    }
    collect(&cache, 6, &mut jars);
    jars.retain(|path| {
        !path
            .file_name()
            .map(|n| n.to_string_lossy().contains("sources"))
            .unwrap_or(false)
    });
    jars.sort();
    Some(vec![
        "-cp".to_string(),
        jars.iter()
            .map(|p| p.display().to_string())
            .collect::<Vec<_>>()
            .join(":"),
        "com.android.tools.build.bundletool.BundleToolMain".to_string(),
    ])
}

// ---- running external tools ----

fn tool_env(tools: &AndroidTools) -> Vec<(String, String)> {
    let mut env = vec![
        ("ZERO_AR_DATE".to_string(), "1".to_string()),
        ("SOURCE_DATE_EPOCH".to_string(), "0".to_string()),
    ];
    if let Some(jdk) = &tools.jdk {
        env.push(("JAVA_HOME".to_string(), jdk.display().to_string()));
        let path = std::env::var("PATH").unwrap_or_default();
        env.push((
            "PATH".to_string(),
            format!("{}:{path}", jdk.join("bin").display()),
        ));
    }
    env
}

fn show_command(program: &Path, args: &[String]) -> String {
    let mut shown = program.display().to_string();
    for arg in args {
        shown.push(' ');
        shown.push_str(arg);
    }
    if shown.len() > 300 {
        // closure54-d: truncate(300) panics when byte 300
        // is inside a multi-byte character (an Arabic
        // project path in a tool command crashed yevc).
        let mut cut = 300;
        while !shown.is_char_boundary(cut) {
            cut -= 1;
        }
        shown.truncate(cut);
        shown.push_str(" ...");
    }
    shown
}

/// Run one build tool, echoing the command (never secrets:
/// passwords travel by environment-variable reference only) and
/// returning captured stdout; failures name the tool and carry
/// the tail of its output.
fn run_tool(
    tools: &AndroidTools,
    program: &Path,
    args: &[String],
    extra_env: &[(String, String)],
    what: &str,
) -> MResult<Vec<u8>> {
    println!("+ {}", show_command(program, args));
    let mut command = Command::new(program);
    command
        .args(args)
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());
    for (key, value) in tool_env(tools).iter().chain(extra_env.iter()) {
        command.env(key, value);
    }
    let output = command
        .output()
        .map_err(|e| MobileError::io(format!("{what}: cannot run {}: {e}", program.display())))?;
    if !output.status.success() {
        let tail = |bytes: &[u8]| {
            let text = String::from_utf8_lossy(bytes).to_string();
            let lines: Vec<&str> = text.lines().collect();
            lines[lines.len().saturating_sub(20)..].join("\n")
        };
        return Err(MobileError::io(format!(
            "{what} failed ({}):\n{}{}",
            output.status,
            tail(&output.stdout),
            tail(&output.stderr)
        )));
    }
    Ok(output.stdout)
}

fn collect_files(dir: &Path, extensions: &[&str], out: &mut Vec<PathBuf>) {
    collect_files_depth(dir, extensions, 32, out);
}

fn collect_files_depth(dir: &Path, extensions: &[&str], depth: usize, out: &mut Vec<PathBuf>) {
    if depth == 0 {
        return;
    }
    let Ok(entries) = std::fs::read_dir(dir) else {
        return;
    };
    let mut paths: Vec<PathBuf> = entries.filter_map(|e| e.ok().map(|e| e.path())).collect();
    paths.sort();
    for path in paths {
        if is_real_dir(&path) {
            collect_files_depth(&path, extensions, depth - 1, out);
        } else if extensions.iter().any(|ext| {
            path.extension()
                .map(|e| e.to_string_lossy().eq_ignore_ascii_case(ext))
                .unwrap_or(false)
        }) {
            out.push(path);
        }
    }
}

/// Fail the build if libyev.so references a symbol absent from
/// the bionic stubs at the app's min API: BIND_NOW resolves
/// every symbol at dlopen, so one glibc-only name (the
/// closure35 crash) makes the app exit on tap before any YEV
/// code runs. Weak symbols are exempt.
fn audit_undefined_symbols(
    tools: &AndroidTools,
    abi: &str,
    triple: &str,
    min_sdk: u32,
    lib: &Path,
) -> MResult<()> {
    let stub_root = tools.sysroot_lib.join(triple);
    let mut api = min_sdk;
    while api > 21 && !stub_root.join(api.to_string()).is_dir() {
        api -= 1;
    }
    let stub_dir = stub_root.join(api.to_string());
    if !stub_dir.is_dir() {
        return Err(MobileError::io(format!(
            "NDK bionic stubs for {triple} API {min_sdk} not found under {}; cannot audit libyev.so symbols",
            stub_root.display()
        )));
    }
    let nm =
        find_executable(&tools.ndk_bin, "llvm-nm").unwrap_or_else(|| tools.ndk_bin.join("llvm-nm"));
    let mut available = BTreeSet::new();
    for name in [
        "libc.so",
        "liblog.so",
        "libandroid.so",
        "libdl.so",
        "libm.so",
    ] {
        let out = run_tool(
            tools,
            &nm,
            &["-D".to_string(), stub_dir.join(name).display().to_string()],
            &[],
            "llvm-nm (bionic stubs)",
        )?;
        for line in String::from_utf8_lossy(&out).lines() {
            let parts: Vec<&str> = line.split_whitespace().collect();
            if parts.len() >= 3 {
                available.insert(parts[2].split('@').next().unwrap_or("").to_string());
            }
        }
    }
    let out = run_tool(
        tools,
        &nm,
        &["-D".to_string(), lib.display().to_string()],
        &[],
        "llvm-nm (libyev.so)",
    )?;
    let mut missing = Vec::new();
    for line in String::from_utf8_lossy(&out).lines() {
        let parts: Vec<&str> = line.split_whitespace().collect();
        if parts.len() == 2 && parts[0] == "U" {
            let symbol = parts[1].split('@').next().unwrap_or("");
            if !available.contains(symbol) {
                missing.push(symbol.to_string());
            }
        }
    }
    if !missing.is_empty() {
        return Err(MobileError::io(format!(
            "{abi}: undefined symbols absent from API {api} bionic (the app would fail to load): {}",
            missing.join(", ")
        )));
    }
    println!("symbol audit {abi}: all undefined symbols exist at API {api}");
    Ok(())
}

// ---- the build pipeline ----

pub struct BuildOptions {
    pub out_dir: Option<PathBuf>,
    pub version_code: u32,
    pub version_name: Option<String>,
    pub keystore: Option<PathBuf>,
    pub abis: Vec<String>,
    pub no_aab: bool,
}

pub struct BuildReport {
    pub apk: PathBuf,
    pub apk_sha256: String,
    pub aab: Option<PathBuf>,
    pub aab_sha256: Option<String>,
    pub sbom: PathBuf,
    pub privacy: PathBuf,
    pub notes: Vec<String>,
}

/// abi -> (yevc emit command, clang target prefix, bionic triple)
const ANDROID_ABIS: [(&str, &str, &str, &str); 2] = [
    (
        "arm64-v8a",
        "emit-asm-aarch64",
        "aarch64-linux-android",
        "aarch64-linux-android",
    ),
    (
        "x86_64",
        "emit-asm",
        "x86_64-linux-android",
        "x86_64-linux-android",
    ),
];

/// Stale-yevc gate (closure39-a). yevc embeds `runtime/*.s`
/// via `include_str!`, so building an APK with a yevc older
/// than the runtime/codegen sources silently ships the
/// pre-fix runtime — the Dec 27 APK was built with a stale
/// yevc and carried the `yev_rt_string_from` LR overwrite
/// closure36-f had already fixed in source. closure49-d:
/// the embedded Android bridge C, logic header, Java shim
/// and this file itself are embedded the same way, so they
/// join the freshness set — a bridge fix (e.g. the
/// closure46 self-deadlock) could otherwise be silently
/// lost by building with a pre-fix yevc. Two guards,
/// mirroring `scripts/build_android_app.py`:
///
/// 1. Freshness: when the yevc source tree is locatable
///    ($YEV_SOURCE_ROOT, the build-time CARGO_MANIFEST_DIR,
///    or an ancestor of the project), refuse if any
///    `runtime/*.s` / `src/codegen*.rs` is not older than
///    the running binary. An installed yevc with no source
///    tree skips this half — guard 2 still applies.
/// 2. Emitted-asm assert: the arm64 asm must contain the
///    fixed string_from (frame `stp x29, x30, [sp, -48]!`,
///    seq kept in callee-saved x21) and must not contain
///    the `str x0, [sp, #8]` saved-LR overwrite, whatever
///    binary emitted it.
fn runtime_source_paths(root: &Path) -> Vec<PathBuf> {
    let mut paths = Vec::new();
    for (dir, keep) in [
        (
            "runtime",
            &(|name: &str| name.ends_with(".s")) as &dyn Fn(&str) -> bool,
        ),
        (
            "src",
            &(|name: &str| name.starts_with("codegen") && name.ends_with(".rs"))
                as &dyn Fn(&str) -> bool,
        ),
        // closure49-d: embedded bridge/shim templates.
        (
            "android",
            &(|name: &str| name == "yev_android_bridge.c" || name == "yev_android_logic.h")
                as &dyn Fn(&str) -> bool,
        ),
        (
            "android/java/com/yev/tasks",
            &(|name: &str| name.ends_with(".java")) as &dyn Fn(&str) -> bool,
        ),
    ] {
        if let Ok(entries) = std::fs::read_dir(root.join(dir)) {
            let mut found: Vec<PathBuf> = entries
                .filter_map(|entry| entry.ok())
                .map(|entry| entry.path())
                .filter(|path| {
                    path.file_name()
                        .and_then(|name| name.to_str())
                        .map(keep)
                        .unwrap_or(false)
                })
                .collect();
            found.sort();
            paths.append(&mut found);
        }
    }
    // This file generates the manifest/template and drives
    // the packaging; a stale copy ships stale packaging.
    let mobile_tools = root.join("src/mobile_tools.rs");
    if mobile_tools.is_file() {
        paths.push(mobile_tools);
    }
    paths
}

/// Sources not strictly older than the binary: the binary
/// may embed an older runtime than these describe.
fn stale_sources(
    exe_mtime: std::time::SystemTime,
    sources: &[(PathBuf, std::time::SystemTime)],
) -> Vec<PathBuf> {
    sources
        .iter()
        .filter(|(_, mtime)| *mtime >= exe_mtime)
        .map(|(path, _)| path.clone())
        .collect()
}

fn assert_yevc_fresh(project_dir: &Path) -> MResult<()> {
    let exe = std::env::current_exe()
        .map_err(|e| MobileError::io(format!("cannot locate the running yevc: {e}")))?;
    let mut candidates: Vec<PathBuf> = Vec::new();
    if let Some(root) = env_nonempty("YEV_SOURCE_ROOT") {
        candidates.push(PathBuf::from(root));
    }
    candidates.push(PathBuf::from(env!("CARGO_MANIFEST_DIR")));
    candidates.extend(project_dir.ancestors().map(|path| path.to_path_buf()));
    let root = candidates.into_iter().find(|root| {
        root.join("runtime/yev_rt_aarch64.s").is_file()
            && root.join("src/codegen_aarch64.rs").is_file()
    });
    let Some(root) = root else {
        // Installed yevc, no source tree to compare against;
        // the emitted-asm assert in build_native_lib is the
        // guard that still catches a stale embedded runtime.
        return Ok(());
    };
    let exe_mtime = std::fs::metadata(&exe)
        .and_then(|meta| meta.modified())
        .map_err(|e| MobileError::io(format!("cannot stat {}: {e}", exe.display())))?;
    let sources: Vec<(PathBuf, std::time::SystemTime)> = runtime_source_paths(&root)
        .into_iter()
        .filter_map(|path| {
            std::fs::metadata(&path)
                .and_then(|meta| meta.modified())
                .ok()
                .map(|mtime| (path, mtime))
        })
        .collect();
    let stale = stale_sources(exe_mtime, &sources);
    if !stale.is_empty() {
        let rel: Vec<String> = stale
            .iter()
            .map(|path| {
                path.strip_prefix(&root)
                    .unwrap_or(path)
                    .display()
                    .to_string()
            })
            .collect();
        return Err(MobileError::refused(format!(
            "stale yevc: {} is not newer than {}; it embeds the runtime from when it was built, so this APK could ship a pre-fix runtime (closure39-a). Rebuild first: cargo build",
            exe.display(),
            rel.join(", ")
        )));
    }
    println!(
        "yevc freshness ok: {} newer than {} runtime/codegen sources",
        exe.display(),
        sources.len()
    );
    Ok(())
}

/// The `yev_rt_string_from` body of emitted asm, if present.
fn string_from_body(asm_text: &str) -> Option<&str> {
    let start = match asm_text.find("\nyev_rt_string_from:") {
        Some(pos) => pos + 1,
        None if asm_text.starts_with("yev_rt_string_from:") => 0,
        None => return None,
    };
    let body = &asm_text[start..];
    Some(match body.find("\n    .globl ") {
        Some(end) => &body[..end],
        None => body,
    })
}

fn assert_fixed_string_from(asm: &[u8], abi: &str) -> MResult<()> {
    if abi != "arm64-v8a" {
        return Ok(());
    }
    let text = String::from_utf8_lossy(asm);
    // Whitespace-insensitive: `str x0, [sp, #8]`,
    // `str x0,[sp,8]` and friends are the same collision.
    let squash = |s: &str| -> String { s.chars().filter(|c| !c.is_whitespace()).collect() };
    let mut problems: Vec<&str> = Vec::new();
    match string_from_body(&text) {
        None => problems.push("yev_rt_string_from missing"),
        Some(body) => {
            let body = squash(body);
            if !body.contains("stpx29,x30,[sp,-48]!") {
                problems.push("missing `stp x29, x30, [sp, -48]!` frame");
            }
            if !body.contains("movx21,x0") {
                problems.push("seq pointer not kept in x21 (missing `mov x21, x0`)");
            }
            if body.contains("strx0,[sp,8]") || body.contains("strx0,[sp,#8]") {
                problems.push("`str x0, [sp, #8]` overwrites saved LR (x30)");
            }
        }
    }
    if !problems.is_empty() {
        return Err(MobileError::refused(format!(
            "emitted {abi} asm has the pre-fix yev_rt_string_from ({}); the yevc that emitted it embeds a stale runtime (closure39-a). Rebuild first: cargo build",
            problems.join("; ")
        )));
    }
    println!("string_from audit {abi}: fixed pattern present (stp -48 frame, seq in x21, no LR collision)");
    Ok(())
}

fn output_slug(cfg: &MobileConfig) -> String {
    let slug: String = cfg
        .package_name
        .chars()
        .map(|c| {
            if c.is_ascii_alphanumeric() || c == '-' || c == '_' {
                c.to_ascii_lowercase()
            } else {
                '-'
            }
        })
        .collect();
    let slug = slug.trim_matches('-').to_string();
    if slug.is_empty() {
        "app".to_string()
    } else {
        slug
    }
}

fn env_nonempty(name: &str) -> Option<String> {
    std::env::var(name).ok().filter(|v| !v.is_empty())
}

/// Build a signed APK (and AAB when bundletool is present) for
/// the project, one command from `mobile init`. Everything is
/// generated from yev.toml [mobile]: name, package, icon and
/// declared permissions only.
pub fn build_android(
    dir: &Path,
    cfg: &MobileConfig,
    options: &BuildOptions,
) -> MResult<BuildReport> {
    ensure_generatable(cfg, "android")?;
    let min_sdk = cfg.min_android_sdk();
    let target_sdk = cfg.target_android_sdk();
    if !(21..=35).contains(&min_sdk) {
        return Err(MobileError::refused(format!(
            "min_android = {min_sdk} is outside the supported 21-35 range (the bridge is proven from API 21); set min_android in [mobile]"
        )));
    }
    if target_sdk < min_sdk || target_sdk > 35 {
        return Err(MobileError::refused(format!(
            "target_android = {target_sdk} must be between min_android ({min_sdk}) and 35"
        )));
    }
    // closure67-d: only >= 1 was checked, so
    // --version-code 3000000000 was accepted here and
    // failed much later in aapt2 ("invalid
    // android:versionCode") after the whole build.
    // 2100000000 is the store maximum.
    if !(1..=2_100_000_000).contains(&options.version_code) {
        return Err(MobileError::refused(
            "--version-code must be between 1 and 2100000000",
        ));
    }
    let version_name = options
        .version_name
        .clone()
        .unwrap_or_else(|| cfg.version.clone());
    let abis: Vec<&(&str, &str, &str, &str)> = ANDROID_ABIS
        .iter()
        .filter(|(abi, _, _, _)| options.abis.iter().any(|want| want == abi))
        .collect();
    if abis.is_empty() {
        return Err(MobileError::refused(
            "no ABI selected; use --abi arm64-v8a,x86_64 (or one of them)",
        ));
    }
    let entry = dir.join(&cfg.entry);
    if !entry.is_file() {
        return Err(MobileError::io(format!(
            "entry {} does not exist (from [package] entry in yev.toml)",
            entry.display()
        )));
    }
    let icon_png = load_icon_png(dir, cfg)?;
    // closure39-a: never package an APK from a yevc older
    // than the runtime/codegen sources it embeds.
    assert_yevc_fresh(dir)?;
    let tools = discover_android_tools(target_sdk, !options.no_aab)?;
    println!("{}", tools.summary());

    let out_dir = options
        .out_dir
        .clone()
        .unwrap_or_else(|| dir.join("build/android"));
    std::fs::create_dir_all(&out_dir)
        .map_err(|e| MobileError::io(format!("cannot create {}: {e}", out_dir.display())))?;
    // closure54-d: the work dir was a predictable
    // /tmp path (pid + slug) that was remove_dir_all'd
    // and recreated: a pre-planted symlink there made
    // the build delete/write through it. Claim a fresh
    // unique directory with create_dir (fails if it
    // already exists) instead.
    let work = {
        let mut claimed = None;
        for attempt in 0..100u32 {
            let nanos = std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .map(|d| d.as_nanos())
                .unwrap_or(0);
            let candidate = std::env::temp_dir().join(format!(
                "yev-mobile-build-{}-{}-{nanos}-{attempt}",
                std::process::id(),
                output_slug(cfg)
            ));
            match std::fs::create_dir(&candidate) {
                Ok(()) => {
                    claimed = Some(candidate);
                    break;
                }
                Err(e) if e.kind() == std::io::ErrorKind::AlreadyExists => {
                    continue;
                }
                Err(e) => {
                    return Err(MobileError::io(format!(
                        "cannot create {}: {e}",
                        candidate.display()
                    )));
                }
            }
        }
        claimed.ok_or_else(|| {
            MobileError::io("cannot claim a fresh build work directory".to_string())
        })?
    };
    let result = build_android_inner(
        dir,
        cfg,
        options,
        &tools,
        &out_dir,
        &work,
        &entry,
        icon_png.as_deref(),
        min_sdk,
        target_sdk,
        &version_name,
        &abis,
    );
    // closure49-d: the injected-contract combined entry
    // lives beside the project entry; remove it on error
    // paths too (build_android_inner only removed it after
    // the ABI loop succeeded, so a failed native build left
    // a stray .yev-android-entry-*.yev in the project).
    let combined = entry.with_file_name(format!(".yev-android-entry-{}.yev", std::process::id()));
    let _ = std::fs::remove_file(&combined);
    match &result {
        Ok(_) => {
            let _ = std::fs::remove_dir_all(&work);
        }
        Err(error) => {
            return Err(MobileError {
                code: error.code,
                message: format!(
                    "{}\nintermediates kept in {}",
                    error.message,
                    work.display()
                ),
            });
        }
    }
    result
}

#[allow(clippy::too_many_arguments)]
fn build_android_inner(
    dir: &Path,
    cfg: &MobileConfig,
    options: &BuildOptions,
    tools: &AndroidTools,
    out_dir: &Path,
    work: &Path,
    entry: &Path,
    icon_png: Option<&[u8]>,
    min_sdk: u32,
    target_sdk: u32,
    version_name: &str,
    abis: &[&(&str, &str, &str, &str)],
) -> MResult<BuildReport> {
    let mut notes: Vec<String> = Vec::new();
    let slug = output_slug(cfg);

    // Generated template (manifest/bridge/shim/resources).
    let gen = work.join("gen");
    for file in android_template_files(cfg, options.version_code, version_name, icon_png) {
        write_bytes(&gen.join(&file.rel), &file.content)?;
    }
    let gen_android = gen.join("android");
    let manifest_path = gen_android.join("AndroidManifest.xml");
    let bridge_path = gen_android.join("yev_android_bridge.c");

    // Signing key: explicit keystore, else the project's stable
    // debug keystore (generated once, reused so installs upgrade
    // in place). Passwords come from the environment only.
    let custom_keystore = options
        .keystore
        .clone()
        .or_else(|| env_nonempty("YEV_KEYSTORE").map(PathBuf::from))
        .or_else(|| env_nonempty("YEV_ANDROID_KEYSTORE").map(PathBuf::from))
        .or_else(|| env_nonempty("ANDROID_KEYSTORE").map(PathBuf::from));
    let (keystore, ks_pass, key_pass, key_alias) = match &custom_keystore {
        Some(path) => {
            if !path.is_file() {
                return Err(MobileError::io(format!(
                    "keystore {} does not exist; create a release key with keytool and keep it backed up outside the repo",
                    path.display()
                )));
            }
            let ks_pass = env_nonempty("YEV_KEYSTORE_PASSWORD").ok_or_else(|| {
                MobileError::refused(
                    "custom keystore needs YEV_KEYSTORE_PASSWORD in the environment (passwords are never taken as flags)",
                )
            })?;
            let key_alias = env_nonempty("YEV_KEY_ALIAS").ok_or_else(|| {
                MobileError::refused(
                    "custom keystore needs YEV_KEY_ALIAS in the environment (the key alias inside the keystore)",
                )
            })?;
            let key_pass = env_nonempty("YEV_KEY_PASSWORD").unwrap_or_else(|| ks_pass.clone());
            (path.clone(), ks_pass, key_pass, key_alias)
        }
        None => {
            let path = dir.join("android/debug.keystore");
            if !(path.is_file() && std::fs::metadata(&path).map(|m| m.len()).unwrap_or(0) > 0) {
                if let Some(parent) = path.parent() {
                    std::fs::create_dir_all(parent).map_err(|e| {
                        MobileError::io(format!("cannot create {}: {e}", parent.display()))
                    })?;
                }
                let dname_name: String = cfg
                    .display_name
                    .chars()
                    .filter(|c| {
                        !matches!(c, ',' | '=' | '+' | '"' | '<' | '>' | ';' | '\\')
                            && !c.is_control()
                    })
                    .collect();
                println!("generating stable debug keystore: {}", path.display());
                run_tool(
                    tools,
                    &tools.keytool,
                    &[
                        "-genkeypair".to_string(),
                        "-keystore".to_string(),
                        path.display().to_string(),
                        "-storepass:env".to_string(),
                        "YEV_DEBUG_KS_PASS".to_string(),
                        "-keypass:env".to_string(),
                        "YEV_DEBUG_KS_PASS".to_string(),
                        "-alias".to_string(),
                        "androiddebugkey".to_string(),
                        "-keyalg".to_string(),
                        "RSA".to_string(),
                        "-keysize".to_string(),
                        "2048".to_string(),
                        "-validity".to_string(),
                        "10000".to_string(),
                        "-dname".to_string(),
                        format!("CN={dname_name} Debug,O=YEV,C=EG"),
                    ],
                    &[("YEV_DEBUG_KS_PASS".to_string(), "android".to_string())],
                    "keytool (debug keystore)",
                )?;
            } else {
                println!("reusing keystore: {}", path.display());
            }
            notes.push(
                "signed with the project debug keystore (android/debug.keystore); pass --keystore with your own release key (YEV_KEYSTORE_PASSWORD/YEV_KEY_ALIAS in the environment) to publish"
                    .to_string(),
            );
            (
                path,
                "android".to_string(),
                "android".to_string(),
                "androiddebugkey".to_string(),
            )
        }
    };
    let sign_env = vec![
        ("YEV_KS_PASS".to_string(), ks_pass),
        ("YEV_KEY_PASS".to_string(), key_pass),
    ];

    // Native libraries per ABI: yevc emit-asm + NDK clang.
    let yevc = std::env::current_exe()
        .map_err(|e| MobileError::io(format!("cannot locate the running yevc: {e}")))?;
    let mut compile_entry = entry.to_path_buf();
    let mut combined_entry: Option<PathBuf> = None;
    let mut libs: Vec<(String, PathBuf)> = Vec::new();
    for (abi, emit, clang_prefix, triple) in abis {
        let asm = run_tool(
            tools,
            &yevc,
            &[emit.to_string(), compile_entry.display().to_string()],
            &[],
            &format!("yevc {emit} ({abi})"),
        )?;
        if libs.is_empty() && combined_entry.is_none() {
            // Contract check on the first ABI's assembly.
            let asm_text = String::from_utf8_lossy(&asm);
            let missing: Vec<&str> = ANDROID_CONTRACT
                .iter()
                .copied()
                .filter(|name| {
                    let label = format!("_YEV{}:", name.replace('_', "__"));
                    !asm_text.contains(&label)
                })
                .collect();
            if missing.len() == ANDROID_CONTRACT.len() {
                // No contract at all: inject the default template
                // app beside the entry (relative imports keep
                // resolving) so an init project builds as-is.
                let source = std::fs::read_to_string(entry).map_err(|e| {
                    MobileError::io(format!("cannot read {}: {e}", entry.display()))
                })?;
                let combined =
                    entry.with_file_name(format!(".yev-android-entry-{}.yev", std::process::id()));
                // closure54-d: write_file follows symlinks;
                // the predictable name beside the entry
                // could be a pre-planted symlink and the
                // build would overwrite its target. Claim
                // it with create_new and refuse if present.
                {
                    use std::io::Write as _;
                    let mut file = std::fs::OpenOptions::new()
                        .write(true)
                        .create_new(true)
                        .open(&combined)
                        .map_err(|e| {
                            MobileError::io(format!(
                                "cannot create {} (refusing to follow an existing file/symlink there): {e}",
                                combined.display()
                            ))
                        })?;
                    file.write_all(
                        format!("{source}\n{}", default_android_contract(cfg)).as_bytes(),
                    )
                    .map_err(|e| {
                        MobileError::io(format!("cannot write {}: {e}", combined.display()))
                    })?;
                }
                notes.push(format!(
                    "entry {} defines no yev_android_* functions; the default template app was injected for this build (run `yevc mobile init` for a scaffold that includes it, or define the contract yourself)",
                    entry.display()
                ));
                compile_entry = combined.clone();
                combined_entry = Some(combined);
                // Re-emit this ABI from the combined entry.
                let asm = run_tool(
                    tools,
                    &yevc,
                    &[emit.to_string(), compile_entry.display().to_string()],
                    &[],
                    &format!("yevc {emit} ({abi})"),
                )?;
                libs.push(build_native_lib(
                    tools,
                    work,
                    abi,
                    clang_prefix,
                    triple,
                    min_sdk,
                    &asm,
                    &bridge_path,
                )?);
                continue;
            } else if !missing.is_empty() {
                return Err(MobileError::refused(format!(
                    "entry {} defines some but not all yev_android_* contract functions; missing: {}. Define all 28 (see the `mobile init` scaffold) or none for the default template app",
                    entry.display(),
                    missing.join(", ")
                )));
            }
        }
        libs.push(build_native_lib(
            tools,
            work,
            abi,
            clang_prefix,
            triple,
            min_sdk,
            &asm,
            &bridge_path,
        )?);
    }
    if let Some(combined) = &combined_entry {
        let _ = std::fs::remove_file(combined);
    }

    // Java shim -> classes.dex (javac + d8).
    let mut java_sources = Vec::new();
    collect_files(&gen_android.join("java"), &["java"], &mut java_sources);
    if java_sources.is_empty() {
        return Err(MobileError::io(
            "generated Java shim sources are missing; this is a yevc bug",
        ));
    }
    let classes_dir = work.join("shim-classes");
    std::fs::create_dir_all(&classes_dir)
        .map_err(|e| MobileError::io(format!("cannot create {}: {e}", classes_dir.display())))?;
    let mut javac_args = vec![
        "-encoding".to_string(),
        "UTF-8".to_string(),
        "-source".to_string(),
        "8".to_string(),
        "-target".to_string(),
        "8".to_string(),
        "-g:none".to_string(),
        "-cp".to_string(),
        tools.android_jar.display().to_string(),
        "-d".to_string(),
        classes_dir.display().to_string(),
    ];
    javac_args.extend(java_sources.iter().map(|path| path.display().to_string()));
    run_tool(tools, &tools.javac, &javac_args, &[], "javac (Java shim)")?;
    let mut class_files = Vec::new();
    collect_files(&classes_dir, &["class"], &mut class_files);
    let dex_dir = work.join("dex");
    std::fs::create_dir_all(&dex_dir)
        .map_err(|e| MobileError::io(format!("cannot create {}: {e}", dex_dir.display())))?;
    let mut d8_args = vec![
        "--lib".to_string(),
        tools.android_jar.display().to_string(),
        "--min-api".to_string(),
        min_sdk.to_string(),
        "--output".to_string(),
        dex_dir.display().to_string(),
    ];
    d8_args.extend(class_files.iter().map(|path| path.display().to_string()));
    run_tool(tools, &tools.build_tool("d8"), &d8_args, &[], "d8")?;
    let dex = dex_dir.join("classes.dex");
    println!(
        "shim dex: {} bytes",
        std::fs::metadata(&dex).map(|m| m.len()).unwrap_or(0)
    );

    // Resources + manifest link (aapt2), APK and proto variant.
    let link_apk = |proto: bool| -> MResult<PathBuf> {
        let compiled = work.join(if proto {
            "compiled-res-proto"
        } else {
            "compiled-res"
        });
        std::fs::create_dir_all(&compiled)
            .map_err(|e| MobileError::io(format!("cannot create {}: {e}", compiled.display())))?;
        let mut res_files = Vec::new();
        collect_files(&gen_android.join("res"), &["xml", "png"], &mut res_files);
        let mut compile_args = vec![
            "compile".to_string(),
            "-o".to_string(),
            compiled.display().to_string(),
        ];
        compile_args.extend(res_files.iter().map(|path| path.display().to_string()));
        run_tool(
            tools,
            &tools.build_tool("aapt2"),
            &compile_args,
            &[],
            "aapt2 compile",
        )?;
        let mut flat: Vec<PathBuf> = std::fs::read_dir(&compiled)
            .map(|entries| {
                entries
                    .filter_map(|e| e.ok().map(|e| e.path()))
                    .filter(|path| path.is_file())
                    .collect()
            })
            .unwrap_or_default();
        flat.sort();
        let unsigned = work.join(if proto {
            "unsigned-proto.apk"
        } else {
            "unsigned.apk"
        });
        let mut link_args = vec![
            "link".to_string(),
            "-o".to_string(),
            unsigned.display().to_string(),
            "-I".to_string(),
            tools.android_jar.display().to_string(),
            "--manifest".to_string(),
            manifest_path.display().to_string(),
            "--min-sdk-version".to_string(),
            min_sdk.to_string(),
            "--target-sdk-version".to_string(),
            target_sdk.to_string(),
            "--version-code".to_string(),
            options.version_code.to_string(),
            "--version-name".to_string(),
            version_name.to_string(),
        ];
        if proto {
            link_args.push("--proto-format".to_string());
        }
        link_args.extend(flat.iter().map(|path| path.display().to_string()));
        run_tool(
            tools,
            &tools.build_tool("aapt2"),
            &link_args,
            &[],
            "aapt2 link",
        )?;
        Ok(unsigned)
    };

    let unsigned = link_apk(false)?;
    let unsigned_bytes = std::fs::read(&unsigned)
        .map_err(|e| MobileError::io(format!("cannot read {}: {e}", unsigned.display())))?;
    let mut entries = zip_read_entries(&unsigned_bytes).map_err(MobileError::io)?;
    entries.push((
        "classes.dex".to_string(),
        std::fs::read(&dex)
            .map_err(|e| MobileError::io(format!("cannot read {}: {e}", dex.display())))?,
    ));
    let mut sorted_libs = libs.clone();
    sorted_libs.sort();
    for (abi, lib) in &sorted_libs {
        entries.push((
            format!("lib/{abi}/libyev.so"),
            std::fs::read(lib)
                .map_err(|e| MobileError::io(format!("cannot read {}: {e}", lib.display())))?,
        ));
    }
    let packed = work.join("packed.apk");
    write_bytes(&packed, &zip_write_stored(&entries))?;
    let aligned = work.join("aligned.apk");
    run_tool(
        tools,
        &tools.build_tool("zipalign"),
        &[
            "-f".to_string(),
            "4".to_string(),
            packed.display().to_string(),
            aligned.display().to_string(),
        ],
        &[],
        "zipalign",
    )?;
    let apk = out_dir.join(format!("{slug}.apk"));
    run_tool(
        tools,
        &tools.build_tool("apksigner"),
        &[
            "sign".to_string(),
            "--ks".to_string(),
            keystore.display().to_string(),
            "--ks-pass".to_string(),
            "env:YEV_KS_PASS".to_string(),
            "--key-pass".to_string(),
            "env:YEV_KEY_PASS".to_string(),
            "--ks-key-alias".to_string(),
            key_alias.clone(),
            "--out".to_string(),
            apk.display().to_string(),
            aligned.display().to_string(),
        ],
        &sign_env,
        "apksigner sign",
    )?;
    let verify = run_tool(
        tools,
        &tools.build_tool("apksigner"),
        &[
            "verify".to_string(),
            "--verbose".to_string(),
            apk.display().to_string(),
        ],
        &[],
        "apksigner verify",
    )?;
    print!("{}", String::from_utf8_lossy(&verify));
    let idsig = PathBuf::from(format!("{}.idsig", apk.display()));
    let _ = std::fs::remove_file(&idsig);
    let apk_bytes = std::fs::read(&apk)
        .map_err(|e| MobileError::io(format!("cannot read {}: {e}", apk.display())))?;
    let apk_sha256 = tools::sha256_hex(&apk_bytes);
    println!("built APK: {} ({} bytes)", apk.display(), apk_bytes.len());
    println!("sha256: {apk_sha256}");

    // Per-release SBOM + privacy report from the packaged APK
    // and the generated manifest actually shipped.
    let (sbom_path, privacy_path) = write_sbom_and_privacy(
        cfg,
        out_dir,
        &slug,
        &apk_bytes,
        &manifest_path,
        options.version_code,
        version_name,
    )?;

    // AAB via bundletool when present (store channel).
    let mut aab = None;
    let mut aab_sha256 = None;
    if options.no_aab {
        notes.push("AAB skipped (--no-aab)".to_string());
    } else if let Some(bundletool) = &tools.bundletool {
        let proto_apk = link_apk(true)?;
        let proto_bytes = std::fs::read(&proto_apk)
            .map_err(|e| MobileError::io(format!("cannot read {}: {e}", proto_apk.display())))?;
        let proto_entries = zip_read_entries(&proto_bytes).map_err(MobileError::io)?;
        let base = work.join("bundle/base");
        let mut module_entries: Vec<(String, Vec<u8>)> = Vec::new();
        for (name, content) in proto_entries {
            let rel = if name == "AndroidManifest.xml" {
                Some("manifest/AndroidManifest.xml".to_string())
            } else if name == "resources.pb" || name.starts_with("res/") {
                Some(name.clone())
            } else {
                None
            };
            if let Some(rel) = rel {
                write_bytes(&base.join(&rel), &content)?;
                module_entries.push((rel, content));
            }
        }
        for (abi, lib) in &sorted_libs {
            let content = std::fs::read(lib)
                .map_err(|e| MobileError::io(format!("cannot read {}: {e}", lib.display())))?;
            let rel = format!("lib/{abi}/libyev.so");
            write_bytes(&base.join(&rel), &content)?;
            module_entries.push((rel, content));
        }
        let dex_content = std::fs::read(&dex)
            .map_err(|e| MobileError::io(format!("cannot read {}: {e}", dex.display())))?;
        write_bytes(&base.join("dex/classes.dex"), &dex_content)?;
        module_entries.push(("dex/classes.dex".to_string(), dex_content));
        module_entries.sort_by(|a, b| a.0.cmp(&b.0));
        let module_zip = work.join("base.zip");
        write_bytes(&module_zip, &zip_write_stored(&module_entries))?;
        let aab_path = out_dir.join(format!("{slug}.aab"));
        let (program, prefix): (PathBuf, Vec<String>) = if bundletool
            .first()
            .map(|a| a.starts_with('-'))
            .unwrap_or(false)
        {
            (tools.java.clone(), bundletool.clone())
        } else {
            (PathBuf::from(&bundletool[0]), Vec::new())
        };
        let mut build_args = prefix.clone();
        build_args.extend([
            "build-bundle".to_string(),
            format!("--modules={}", module_zip.display()),
            format!("--output={}", aab_path.display()),
            "--overwrite".to_string(),
        ]);
        run_tool(tools, &program, &build_args, &[], "bundletool build-bundle")?;
        let mut validate_args = prefix;
        validate_args.extend([
            "validate".to_string(),
            format!("--bundle={}", aab_path.display()),
        ]);
        run_tool(tools, &program, &validate_args, &[], "bundletool validate")?;
        run_tool(
            tools,
            &tools.jarsigner,
            &[
                "-keystore".to_string(),
                keystore.display().to_string(),
                "-storepass:env".to_string(),
                "YEV_KS_PASS".to_string(),
                "-keypass:env".to_string(),
                "YEV_KEY_PASS".to_string(),
                aab_path.display().to_string(),
                key_alias.clone(),
            ],
            &sign_env,
            "jarsigner (AAB)",
        )?;
        let aab_bytes = std::fs::read(&aab_path)
            .map_err(|e| MobileError::io(format!("cannot read {}: {e}", aab_path.display())))?;
        let digest = tools::sha256_hex(&aab_bytes);
        println!(
            "built AAB: {} ({} bytes)",
            aab_path.display(),
            aab_bytes.len()
        );
        println!("sha256: {digest}");
        aab = Some(aab_path);
        aab_sha256 = Some(digest);
    } else {
        notes.push(
            "AAB skipped: bundletool not found (set BUNDLETOOL_JAR to the standalone bundletool jar, or install bundletool on PATH); the signed APK above is complete"
                .to_string(),
        );
    }

    Ok(BuildReport {
        apk,
        apk_sha256,
        aab,
        aab_sha256,
        sbom: sbom_path,
        privacy: privacy_path,
        notes,
    })
}

#[allow(clippy::too_many_arguments)]
fn build_native_lib(
    tools: &AndroidTools,
    work: &Path,
    abi: &str,
    clang_prefix: &str,
    triple: &str,
    min_sdk: u32,
    asm: &[u8],
    bridge_path: &Path,
) -> MResult<(String, PathBuf)> {
    // closure39-a: refuse pre-fix string_from asm outright,
    // whatever binary emitted it.
    assert_fixed_string_from(asm, abi)?;
    let asm_path = work.join(format!("yev-{abi}.s"));
    write_bytes(&asm_path, asm)?;
    // Highest clang wrapper at or below min_sdk (targeting a
    // lower API than minSdk is safe; the symbol audit still
    // checks at min_sdk).
    let mut clang = None;
    let mut api = min_sdk;
    while api >= 21 {
        let candidate = format!("{clang_prefix}{api}-clang");
        if let Some(path) = find_executable(&tools.ndk_bin, &candidate) {
            clang = Some(path);
            break;
        }
        api -= 1;
    }
    let clang = clang.ok_or_else(|| {
        MobileError::io(format!(
            "NDK clang wrapper {clang_prefix}<api>-clang (api 21-{min_sdk}) not found in {}; the NDK install looks incomplete",
            tools.ndk_bin.display()
        ))
    })?;
    let lib = work.join(abi).join("libyev.so");
    if let Some(parent) = lib.parent() {
        std::fs::create_dir_all(parent)
            .map_err(|e| MobileError::io(format!("cannot create {}: {e}", parent.display())))?;
    }
    // closure41: no outline atomics on arm64 (dlopen-time
    // cpu-features probing on device; see
    // scripts/build_android_app.py).
    let mut clang_args: Vec<String> = vec![
        "-shared".to_string(),
        "-O2".to_string(),
        "-Wall".to_string(),
        "-Wextra".to_string(),
        "-Werror".to_string(),
        // closure54-d: standard native hardening was
        // absent (no stack protector / fortify / full
        // RELRO) on the shipped libyev.so.
        "-fstack-protector-strong".to_string(),
        "-D_FORTIFY_SOURCE=2".to_string(),
        "-Wl,-z,relro,-z,now".to_string(),
        "-fno-ident".to_string(),
        "-Wdate-time".to_string(),
        // The YEV runtime references its own writable
        // globals PC-relative; bind them locally so the
        // shared library links on x86_64 as well as arm64.
        "-Wl,-Bsymbolic".to_string(),
        // 16 KiB page-size devices (Android 15+): LOAD
        // segments must be 16 KiB aligned or the library
        // fails to load and the app exits on tap. Same
        // flag as scripts/build_android_app.py.
        "-Wl,-z,max-page-size=16384".to_string(),
        "-o".to_string(),
        lib.display().to_string(),
        asm_path.display().to_string(),
        bridge_path.display().to_string(),
        "-llog".to_string(),
        "-landroid".to_string(),
    ];
    if abi == "arm64-v8a" {
        clang_args.insert(2, "-mno-outline-atomics".to_string());
    }
    run_tool(
        tools,
        &clang,
        &clang_args,
        &[],
        &format!("NDK clang ({abi})"),
    )?;
    let strip = find_executable(&tools.ndk_bin, "llvm-strip")
        .unwrap_or_else(|| tools.ndk_bin.join("llvm-strip"));
    run_tool(
        tools,
        &strip,
        &["--strip-all".to_string(), lib.display().to_string()],
        &[],
        &format!("llvm-strip ({abi})"),
    )?;
    audit_undefined_symbols(tools, abi, triple, min_sdk, &lib)?;
    println!(
        "native lib {abi}: {} bytes",
        std::fs::metadata(&lib).map(|m| m.len()).unwrap_or(0)
    );
    Ok((abi.to_string(), lib))
}

/// SBOM (CycloneDX 1.5) + privacy report derived from the APK
/// and manifest actually packaged, not hand-maintained.
fn write_sbom_and_privacy(
    cfg: &MobileConfig,
    out_dir: &Path,
    slug: &str,
    apk_bytes: &[u8],
    manifest_path: &Path,
    version_code: u32,
    version_name: &str,
) -> MResult<(PathBuf, PathBuf)> {
    let mut entries = zip_read_entries(apk_bytes).map_err(MobileError::io)?;
    entries.sort_by(|a, b| a.0.cmp(&b.0));
    let components = entries
        .iter()
        .map(|(name, content)| {
            format!(
                "    {{\"type\": \"file\", \"name\": \"{}\", \"hashes\": [{{\"alg\": \"SHA-256\", \"content\": \"{}\"}}], \"properties\": [{{\"name\": \"yev:size-bytes\", \"value\": \"{}\"}}]}}",
                tools::json_escape(name),
                tools::sha256_hex(content),
                content.len()
            )
        })
        .collect::<Vec<_>>()
        .join(",\n");
    let sbom = format!(
        "{{\n  \"bomFormat\": \"CycloneDX\",\n  \"specVersion\": \"1.5\",\n  \"metadata\": {{\"component\": {{\"type\": \"application\", \"name\": \"{}\", \"version\": \"{}\", \"properties\": [{{\"name\": \"yev:version-code\", \"value\": \"{version_code}\"}}]}}}},\n  \"components\": [\n{components}\n  ]\n}}\n",
        tools::json_escape(cfg.app_id()),
        tools::json_escape(version_name)
    );
    let sbom_path = out_dir.join(format!("{slug}.sbom.json"));
    write_file(&sbom_path, &sbom)?;

    let manifest = std::fs::read_to_string(manifest_path)
        .map_err(|e| MobileError::io(format!("cannot read {}: {e}", manifest_path.display())))?;
    let extract = |needle: &str| -> Vec<String> {
        let mut found = BTreeSet::new();
        let mut rest = manifest.as_str();
        while let Some(pos) = rest.find(needle) {
            let tail = &rest[pos + needle.len()..];
            if let Some(end) = tail.find('"') {
                found.insert(tail[..end].to_string());
            }
            rest = &rest[pos + needle.len()..];
        }
        found.into_iter().collect()
    };
    let permissions = extract("uses-permission android:name=\"");
    let features = extract("uses-feature android:name=\"");
    let internet = permissions
        .iter()
        .any(|p| p == "android.permission.INTERNET");
    let privacy = format!(
        "{{\n  \"package\": \"{}\",\n  \"versionName\": \"{}\",\n  \"versionCode\": {version_code},\n  \"permissions\": [{}],\n  \"optionalFeatures\": [{}],\n  \"internetPermission\": {internet},\n  \"allowBackup\": {},\n  \"cleartextTraffic\": {},\n  \"dataCollection\": \"{}\"\n}}\n",
        tools::json_escape(cfg.app_id()),
        tools::json_escape(version_name),
        json_string_list(&permissions),
        json_string_list(&features),
        manifest.contains("android:allowBackup=\"true\""),
        manifest.contains("android:usesCleartextTraffic=\"true\""),
        if internet {
            "INTERNET permission declared in yev.toml; see the privacy report (`yevc mobile privacy`) for the declared inventory"
        } else {
            "none: no INTERNET permission, all state stays on device"
        }
    );
    let privacy_path = out_dir.join(format!("{slug}.privacy.json"));
    write_file(&privacy_path, &privacy)?;
    println!("wrote SBOM: {}", sbom_path.display());
    println!("wrote privacy report: {}", privacy_path.display());
    Ok((sbom_path, privacy_path))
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
     \x20 yevc mobile build <dir> [--out <dir>] [--version-code N] [--version-name X] [--keystore <path>] [--abi arm64-v8a,x86_64] [--no-aab]\n\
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
            println!("build the Android app: yevc mobile build {dir}");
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

fn cmd_mobile_build(args: &[String]) -> ExitCode {
    let mut dir: Option<String> = None;
    let mut options = BuildOptions {
        out_dir: None,
        version_code: 1,
        version_name: None,
        keystore: None,
        abis: vec!["arm64-v8a".to_string(), "x86_64".to_string()],
        no_aab: false,
    };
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
            "--out" | "-o" => match take_value(&mut i) {
                Some(v) => options.out_dir = Some(PathBuf::from(v)),
                None => return usage_error("`mobile build --out` needs a directory"),
            },
            "--version-code" => match take_value(&mut i) {
                Some(v) => match v.trim().parse::<u32>() {
                    Ok(n) if (1..=2_100_000_000).contains(&n) => options.version_code = n,
                    _ => return usage_error(
                        "`mobile build --version-code` needs an integer between 1 and 2100000000",
                    ),
                },
                None => return usage_error("`mobile build --version-code` needs a number"),
            },
            "--version-name" => match take_value(&mut i) {
                Some(v) => options.version_name = Some(v),
                None => return usage_error("`mobile build --version-name` needs a version"),
            },
            "--keystore" => match take_value(&mut i) {
                Some(v) => options.keystore = Some(PathBuf::from(v)),
                None => return usage_error("`mobile build --keystore` needs a path"),
            },
            "--abi" | "--abis" => match take_value(&mut i) {
                Some(v) => {
                    options.abis = v
                        .split(',')
                        .map(|abi| abi.trim().to_string())
                        .filter(|abi| !abi.is_empty())
                        .collect();
                    if options
                        .abis
                        .iter()
                        .any(|abi| !matches!(abi.as_str(), "arm64-v8a" | "x86_64"))
                    {
                        return usage_error("`mobile build --abi` takes arm64-v8a and/or x86_64");
                    }
                }
                None => return usage_error("`mobile build --abi` needs arm64-v8a,x86_64"),
            },
            "--no-aab" => {
                options.no_aab = true;
                i += 1;
            }
            other if other.starts_with('-') => {
                return usage_error(&format!("unknown flag `{other}` for `mobile build`"));
            }
            other => {
                if dir.is_some() {
                    return usage_error("`mobile build` takes exactly one project directory");
                }
                dir = Some(other.to_string());
                i += 1;
            }
        }
    }
    let Some(dir) = dir else {
        return usage_error("`mobile build` takes a project directory");
    };
    let dir_path = Path::new(&dir);
    let cfg = match mobile_exit(load_config(dir_path)) {
        Ok(cfg) => cfg,
        Err(code) => return code,
    };
    println!(
        "mobile build {} ({}) in {dir}",
        cfg.display_name,
        cfg.app_id()
    );
    match mobile_exit(build_android(dir_path, &cfg, &options)) {
        Ok(report) => {
            println!("APK: {} sha256:{}", report.apk.display(), report.apk_sha256);
            if let Some(aab) = &report.aab {
                println!(
                    "AAB: {} sha256:{}",
                    aab.display(),
                    report.aab_sha256.as_deref().unwrap_or("-")
                );
            }
            println!("SBOM: {}", report.sbom.display());
            println!("privacy: {}", report.privacy.display());
            for note in &report.notes {
                println!("note: {note}");
            }
            ExitCode::SUCCESS
        }
        Err(code) => code,
    }
}

pub fn cmd_mobile(args: &[String], version: &str) -> ExitCode {
    let Some(sub) = args.first().map(|s| s.as_str()) else {
        return usage_error(
            "`mobile` needs a subcommand: init, check, build, privacy, release, android or ios",
        );
    };
    let rest = &args[1..];
    match sub {
        "init" => cmd_mobile_init(rest),
        "check" => cmd_mobile_check(rest),
        "build" => cmd_mobile_build(rest),
        "privacy" => cmd_mobile_privacy(rest),
        "release" => cmd_mobile_release(rest, version),
        "android" | "ios" => cmd_mobile_generate(sub, rest),
        other => usage_error(&format!(
            "unknown mobile subcommand `{other}` (init, check, build, privacy, release, android, ios)"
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
        // closure67-d: a Java reserved segment makes
        // the generated shim package uncompilable.
        assert!(!valid_android_id("com.example.class"));
        assert!(!valid_android_id("com.new.app"));
        assert!(!valid_android_id("int.example.app"));
        assert!(!valid_common_id("com.example.true"));
        // Contextual keywords are legal package segments.
        assert!(valid_android_id("com.example.record"));
        assert!(valid_android_id("com.example.var"));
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
    fn zip_roundtrip_and_inflate_known_vector() {
        let entries = vec![
            ("AndroidManifest.xml".to_string(), b"<manifest/>".to_vec()),
            ("lib/arm64-v8a/libyev.so".to_string(), vec![7u8; 1000]),
        ];
        let archive = zip_write_stored(&entries);
        assert_eq!(zip_read_entries(&archive).unwrap(), entries);
        // Reproducible: same entries, same bytes.
        assert_eq!(zip_write_stored(&entries), archive);
        // Raw DEFLATE stream produced by zlib for a known input.
        let hex = "8b740d53c8cd4fcacc4955482acdcc4951c8cc4bcb492c495528492d2ed153881c951e95a69634032313330b2b1b3b072717370f2f1fbf80a090b088a898b884a494b48cac9cbc82a292b28aaa9aba86a696b68eae9ebe81a191b189a999b985a595b58dad9dbd83a393b38bab9bbb87a797b78faf9f7f4060507048685878446454744c6c5c7c426252724a6a5a7a466656764e6e5e7e4161517149695979456555754d6d5d7d436353734b6b5b7b476757774f6f5fff848993264f993a6dfa8c99b366cf993b6ffe82858b162f59ba6cf98a95ab56af59bb6efd868d9b366fd9ba6dfb8e9dbb76efd9bb6fff8183870e1f397aecf88993a74e9f397beefc858b972e5fb97aedfa8d9bb76edfb97beffe83878f1e3f79faecf98b97af5ebf79fbeefd878f9f3e7ff9faedfb8f9fbf7efff9fbef3f00";
        let compressed: Vec<u8> = (0..hex.len())
            .step_by(2)
            .map(|i| u8::from_str_radix(&hex[i..i + 2], 16).unwrap())
            .collect();
        let mut expected = b"YEV mobile build inflate test. ".repeat(20);
        expected.extend(0u8..=255);
        assert_eq!(inflate(&compressed, expected.len()).unwrap(), expected);
        assert_eq!(crc32(&expected), 4255798771);
    }

    #[test]
    fn android_template_is_parameterised_not_tasks() {
        for (name, id) in [
            ("متجر فازي", "com.example.store"),
            ("Notes", "org.sample.notes_app"),
        ] {
            let cfg = parse_mobile_config(&format!(
                "[package]\nname = \"app\"\nversion = \"1.2.3\"\nentry = \"src/main.yev\"\n\n[mobile]\nname = \"{name}\"\nid = \"{id}\"\napplication_id = \"{id}\"\nplatforms = [\"android\"]\nmin_android = 24\n\n[mobile.permissions]\nnotifications = \"Remind you.\"\nvibration = \"Haptic feedback.\"\n"
            ))
            .unwrap();
            let files = android_template_files(&cfg, 7, "1.2.3", None);
            let all: String = files
                .iter()
                .map(|f| String::from_utf8_lossy(&f.content).to_string())
                .collect::<Vec<_>>()
                .join("\n");
            assert!(
                !all.contains("com.yev.tasks"),
                "template leaks Tasks package"
            );
            assert!(!all.contains("com/yev/tasks"), "template leaks Tasks path");
            assert!(
                !all.contains("Java_com_yev_tasks"),
                "template leaks Tasks JNI"
            );
            assert!(!all.contains("yevtasks"), "template leaks Tasks scheme");
            // closure60-d: export default name is per-app.
            assert!(
                !all.contains("yev-tasks"),
                "template leaks Tasks export name"
            );
            assert!(all.contains(&format!("package {id};")));
            assert!(all.contains(&format!("{id}.YevActivity")));
            assert!(all.contains(&format!("{id}.fileprovider")));
            assert!(all.contains(&format!(
                "Java_{}_YevActivity_nativeWarmIntent",
                jni_escape_package(id)
            )));
            // Permissions only in the manifest (the bridge code
            // maps adapter names to permission strings, but only
            // declared permissions are requested): declared ones
            // present, others absent.
            let manifest = files
                .iter()
                .find(|f| f.rel == "android/AndroidManifest.xml")
                .map(|f| String::from_utf8_lossy(&f.content).to_string())
                .unwrap();
            assert!(manifest.contains("android.permission.POST_NOTIFICATIONS"));
            assert!(manifest.contains("android.permission.VIBRATE"));
            assert!(!manifest.contains("android.permission.CAMERA"));
            assert!(!manifest.contains("android.permission.INTERNET"));
            let rels: Vec<&str> = files.iter().map(|f| f.rel.as_str()).collect();
            assert!(rels.contains(&"android/AndroidManifest.xml"));
            assert!(rels.contains(&"android/yev_android_bridge.c"));
            assert!(rels.iter().any(|r| r.ends_with("YevActivity.java")));
            assert!(rels.contains(&"android/res/mipmap-anydpi-v26/ic_launcher.xml"));
        }
        assert_eq!(
            jni_escape_package("org.sample.notes_app"),
            "org_sample_notes_1app"
        );
    }

    #[test]
    fn launcher_icons_are_per_app_identity() {
        let apps = [
            ("نبض", "com.yev.studio.nabdh", "pulse"),
            ("سوقنا", "com.yev.studio.souqna", "cart"),
            ("طقسي", "com.yev.studio.taqsi", "sun"),
            ("صرفي", "com.yev.studio.sarfi", "coin"),
            ("مكتبتي", "com.yev.studio.maktabati", "book"),
            ("لياقتي", "com.yev.studio.liyaqati", "heart"),
            ("وسائط", "com.yev.wasait", "media"),
        ];
        let mut foregrounds = std::collections::BTreeSet::new();
        for (name, id, style) in apps {
            let cfg = MobileConfig {
                display_name: name.to_string(),
                application_id: id.to_string(),
                ..Default::default()
            };
            assert_eq!(icon_identity(&cfg).style, style, "{name}");
            let files = android_template_files(&cfg, 1, "1.0.0", None);
            let rels: Vec<&str> = files.iter().map(|f| f.rel.as_str()).collect();
            for rel in [
                "android/res/mipmap-anydpi-v26/ic_launcher.xml",
                "android/res/mipmap-anydpi/ic_launcher.xml",
                "android/res/mipmap-mdpi/ic_launcher.png",
                "android/res/mipmap-hdpi/ic_launcher.png",
                "android/res/mipmap-xhdpi/ic_launcher.png",
                "android/res/mipmap-xxhdpi/ic_launcher.png",
                "android/res/mipmap-xxxhdpi/ic_launcher.png",
            ] {
                assert!(rels.contains(&rel), "{name} missing {rel}");
            }
            let fg = files
                .iter()
                .find(|f| f.rel.ends_with("ic_launcher_foreground.xml"))
                .unwrap();
            assert!(foregrounds.insert(fg.content.clone()), "{name} icon reused");
            let png = files
                .iter()
                .find(|f| f.rel.contains("mipmap-xxxhdpi"))
                .unwrap();
            assert!(png.content.starts_with(b"\x89PNG\r\n\x1a\n"));
            assert_eq!(
                u32::from_be_bytes(png.content[16..20].try_into().unwrap()),
                192
            );
        }
        // Unknown apps still derive a stable non-uniform identity.
        let cfg = MobileConfig {
            display_name: "تطبيق جديد".to_string(),
            application_id: "com.example.newapp".to_string(),
            ..Default::default()
        };
        assert_ne!(icon_identity(&cfg).style, "");
        assert_ne!(icon_identity(&cfg).color, "#00C853");
    }

    #[test]
    fn closure55d_android_string_value() {
        // Ordinary names stay plain.
        assert_eq!(android_string_value("عاداتي"), "عاداتي");
        assert_eq!(android_string_value("A & B"), "A &amp; B");
        // Reference-looking / padded names are quoted so
        // aapt2 keeps them literal (verified against
        // aapt2 compile+link: unquoted @string/foo fails
        // the link, @android:string/ok silently renames
        // the app, padding is trimmed).
        assert_eq!(android_string_value("@string/foo"), "\"@string/foo\"");
        assert_eq!(
            android_string_value("@android:string/ok"),
            "\"@android:string/ok\""
        );
        assert_eq!(android_string_value("?attr/foo"), "\"?attr/foo\"");
        assert_eq!(android_string_value("  padded  "), "\"  padded  \"");
        // Quotes/backslashes inside a quoted value reach
        // aapt2 escaped, not as string delimiters.
        assert_eq!(
            android_string_value("@a \"b\" \\ c"),
            "\"@a \\&quot;b\\&quot; \\\\ c\""
        );
        // The generated strings.xml carries
        // formatted="false" so a %-name compiles.
        let cfg = parse_mobile_config(
            "[package]\nname = \"app\"\nversion = \"1.0.0\"\nentry = \"src/main.yev\"\n\n[mobile]\nname = \"50% off %s sale\"\nid = \"com.example.sale\"\nplatforms = [\"android\"]\nmin_android = 24\n",
        )
        .unwrap();
        let files = android_template_files(&cfg, 1, "1.0.0", None);
        let strings = files
            .iter()
            .find(|f| f.rel == "android/res/values/strings.xml")
            .map(|f| String::from_utf8_lossy(&f.content).to_string())
            .unwrap();
        assert!(strings.contains("formatted=\"false\""), "{strings}");
        assert!(strings.contains("50% off %s sale"), "{strings}");
    }

    #[test]
    fn closure56d_android_string_value() {
        // Apostrophe / backslash / interior whitespace
        // names are quoted so aapt2 keeps them literal
        // (verified compile+link+dump: unquoted
        // "Bob's App" fails compile, "C:\\path" ships
        // as "C:path").
        // xml_escape renders ' as &apos;; the XML parser resolves
        // it back inside the quotes, so the label is Bob's App
        // (verified against aapt2 compile+link+dump).
        assert_eq!(android_string_value("Bob's App"), "\"Bob&apos;s App\"");
        assert_eq!(android_string_value("C:\\path"), "\"C:\\\\path\"");
        assert_eq!(android_string_value("line1\nline2"), "\"line1\nline2\"");
        // Ordinary names still stay plain.
        assert_eq!(android_string_value("My App"), "My App");
    }

    #[test]
    fn closure57d_xml_comment_and_escape() {
        // "---" used to become "- --" (still illegal
        // inside an XML comment); no "--" may remain.
        assert!(!xml_comment("a---b").contains("--"));
        assert!(!xml_comment("----").contains("--"));
        assert_eq!(xml_comment("plain"), "plain");
        // U+FFFE/U+FFFF are invalid XML 1.0 characters.
        assert_eq!(xml_escape("a\u{fffe}b\u{ffff}c"), "abc");
        assert_eq!(android_string_value("a\u{fffe}b"), "ab");
    }

    #[test]
    fn closure59d_system_dark_rtl_and_theme() {
        // Generated manifest uses the light/night theme
        // pair, not the fixed dark platform theme.
        let cfg = parse_mobile_config(
            "[package]\nname = \"app\"\nversion = \"1.0.0\"\nentry = \"src/main.yev\"\n\n[mobile]\nname = \"Notes\"\nid = \"com.example.notes\"\nplatforms = [\"android\"]\nmin_android = 24\n",
        )
        .unwrap();
        let files = android_template_files(&cfg, 1, "1.0.0", None);
        let get = |rel: &str| {
            files
                .iter()
                .find(|f| f.rel == rel)
                .map(|f| String::from_utf8_lossy(&f.content).to_string())
                .unwrap_or_default()
        };
        let manifest = get("android/AndroidManifest.xml");
        assert!(manifest.contains("@style/YevTheme"), "{manifest}");
        assert!(
            !manifest.contains("Theme.Material.NoActionBar"),
            "{manifest}"
        );
        assert!(get("android/res/values/themes.xml").contains("Theme.Material.Light.NoActionBar"));
        assert!(get("android/res/values-night/themes.xml").contains("Theme.Material.NoActionBar"));
        // Shim reports the system bits; the default
        // contract applies them only on change.
        let shim = files
            .iter()
            .find(|f| f.rel.ends_with("YevActivity.java"))
            .map(|f| String::from_utf8_lossy(&f.content).to_string())
            .unwrap();
        assert!(shim.contains("OS_SYSTEM_DARK = 64"), "{shim}");
        assert!(shim.contains("OS_SYSTEM_RTL = 128"), "{shim}");
        let contract = default_android_contract(&cfg);
        assert!(contract.contains("system_dark: Int"), "{contract}");
        assert!(contract.contains("os_bits & 64"), "{contract}");
        assert!(contract.contains("os_bits & 128"), "{contract}");
    }

    #[test]
    fn closure66d_data_extraction_rules() {
        // allowBackup="false" alone does not stop
        // device-to-device transfer on Android 12+;
        // the generated manifest must reference rules
        // excluding every domain from both sections.
        let cfg = parse_mobile_config(
            "[package]\nname = \"app\"\nversion = \"1.0.0\"\nentry = \"src/main.yev\"\n\n[mobile]\nname = \"Notes\"\nid = \"com.example.notes\"\nplatforms = [\"android\"]\nmin_android = 21\n",
        )
        .unwrap();
        let files = android_template_files(&cfg, 1, "1.0.0", None);
        let get = |rel: &str| {
            files
                .iter()
                .find(|f| f.rel == rel)
                .map(|f| String::from_utf8_lossy(&f.content).to_string())
                .unwrap_or_default()
        };
        let manifest = get("android/AndroidManifest.xml");
        assert!(manifest.contains("android:allowBackup=\"false\""));
        assert!(
            manifest.contains("android:dataExtractionRules=\"@xml/data_extraction_rules\""),
            "{manifest}"
        );
        let rules = get("android/res/xml/data_extraction_rules.xml");
        for section in ["<cloud-backup>", "<device-transfer>"] {
            assert!(rules.contains(section), "{rules}");
        }
        for domain in [
            "root",
            "file",
            "database",
            "sharedpref",
            "external",
            "device_root",
            "device_file",
            "device_database",
            "device_sharedpref",
        ] {
            assert_eq!(
                rules
                    .matches(&format!("<exclude domain=\"{domain}\""))
                    .count(),
                2,
                "{domain} must be excluded in both sections"
            );
        }
    }

    #[test]
    fn closure58d_template_entry_name() {
        // A newline in the entry name must not break out
        // of the shim's // line comment into Java code.
        assert_eq!(template_entry_name("src/a\nb.yev"), "a_b.yev");
        assert!(!template_entry_name("src/a\rb.yev").contains('\r'));
        assert_eq!(template_entry_name("src/main.yev"), "main.yev");
        assert_eq!(
            template_entry_name("src/\u{627}\u{644}\u{639}\u{627}\u{62f}\u{627}\u{62a}.yev"),
            "\u{627}\u{644}\u{639}\u{627}\u{62f}\u{627}\u{62a}.yev"
        );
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

    #[test]
    fn closure39_stale_yevc_gate() {
        use std::time::{Duration, SystemTime};
        let exe = SystemTime::UNIX_EPOCH + Duration::from_secs(1_000);
        let sources = vec![
            (
                PathBuf::from("runtime/yev_rt_aarch64.s"),
                exe - Duration::from_secs(1),
            ),
            (
                PathBuf::from("src/codegen_aarch64.rs"),
                exe + Duration::from_secs(1),
            ),
            // Equal mtime is not "newer": still stale.
            (PathBuf::from("runtime/yev_rt.s"), exe),
        ];
        assert_eq!(
            stale_sources(exe, &sources),
            vec![
                PathBuf::from("src/codegen_aarch64.rs"),
                PathBuf::from("runtime/yev_rt.s"),
            ]
        );
        // The gate's source set covers the embedded runtime
        // and both codegen files in this very tree.
        let paths = runtime_source_paths(Path::new(env!("CARGO_MANIFEST_DIR")));
        let names: Vec<String> = paths
            .iter()
            .map(|path| path.display().to_string())
            .collect();
        assert!(
            names
                .iter()
                .any(|name| name.ends_with("runtime/yev_rt_aarch64.s")),
            "{names:?}"
        );
        assert!(
            names
                .iter()
                .any(|name| name.ends_with("src/codegen_aarch64.rs")),
            "{names:?}"
        );
        assert!(
            names.iter().any(|name| name.ends_with("src/codegen.rs")),
            "{names:?}"
        );
        // closure49-d: embedded bridge/shim/mobile_tools.
        for want in [
            "android/yev_android_bridge.c",
            "android/yev_android_logic.h",
            "android/java/com/yev/tasks/YevActivity.java",
            "android/java/com/yev/tasks/YevLauncher.java",
            "src/mobile_tools.rs",
        ] {
            assert!(
                names.iter().any(|name| name.ends_with(want)),
                "missing {want} in {names:?}"
            );
        }
    }

    #[test]
    fn collectors_do_not_follow_symlink_cycles() {
        // closure50-d: a symlinked dir pointing at its own
        // parent used to recurse forever in both collectors.
        let base = std::env::temp_dir().join(format!("yev-collect-cycle-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&base);
        std::fs::create_dir_all(base.join("sub")).unwrap();
        std::fs::write(base.join("sub/main.yev"), "fn main() {}").unwrap();
        std::fs::write(base.join("sub/A.java"), "class A {}").unwrap();
        #[cfg(unix)]
        std::os::unix::fs::symlink(&base, base.join("sub/loop")).unwrap();
        let mut sources = Vec::new();
        collect_source_files(&base, &mut sources);
        assert_eq!(sources.len(), 1, "{sources:?}");
        let mut java = Vec::new();
        collect_files(&base, &["java"], &mut java);
        assert_eq!(java.len(), 1, "{java:?}");
        let _ = std::fs::remove_dir_all(&base);
    }

    #[test]
    fn closure39_fixed_string_from_assert() {
        let fixed = b"    .globl yev_rt_string_from\nyev_rt_string_from:\n    stp x29, x30, [sp, -48]!\n    mov x29, sp\n    str x21, [sp, 32]\n    mov x0, 24\n    bl yev_rt_alloc_zero\n    mov x21, x0\n    ldp x29, x30, [sp], 48\n    ret\n\n    .globl yev_rt_string_concat\nyev_rt_string_concat:\n    str x0, [sp, 8]\n    ret\n";
        // The collision check is scoped to string_from: the
        // same store in the next function must not trip it.
        assert!(assert_fixed_string_from(fixed, "arm64-v8a").is_ok());
        // x86_64 asm has no AArch64 string_from to assert.
        assert!(assert_fixed_string_from(b"yev_rt_string_from:\n    ret\n", "x86_64").is_ok());
        // Pre-fix body: seq at [sp, 8] over saved LR.
        let prefix = b"yev_rt_string_from:\n    stp x29, x30, [sp, -32]!\n    mov x29, sp\n    mov x0, 24\n    bl yev_rt_alloc_zero\n    str x0, [sp, #8]\n    ldp x29, x30, [sp], 32\n    ret\n";
        let err = assert_fixed_string_from(prefix, "arm64-v8a").unwrap_err();
        assert!(err.message.contains("pre-fix"), "{}", err.message);
        assert!(err.message.contains("saved LR"), "{}", err.message);
        // Missing function is refused, not waved through.
        assert!(assert_fixed_string_from(b"main:\n    ret\n", "arm64-v8a").is_err());
    }

    #[test]
    fn closure54d_sdk_and_permission_manifest() {
        let base = "[package]\nname = \"x\"\n\n[mobile]\nid = \"com.example.x\"\nplatforms = [\"android\"]\nmin_android = 24\ntarget_android = 34\n\n[mobile.permissions]\nbluetooth = \"Find nearby devices you pair with.\"\n";
        let cfg = parse_mobile_config(base).unwrap();
        assert!(ensure_generatable(&cfg, "android").is_ok());
        let manifest = android_manifest_version(&cfg, 1, "1.0");
        // The session needs SCAN (API 31+) and CONNECT;
        // legacy pair is maxSdk-capped.
        assert!(manifest.contains("BLUETOOTH_SCAN"));
        assert!(manifest.contains("BLUETOOTH_CONNECT"));
        assert!(
            manifest.contains("android.permission.BLUETOOTH_ADMIN\" android:maxSdkVersion=\"30\"")
        );
        for bad in [
            base.replace("min_android = 24", "min_android = \"abc\""),
            base.replace("min_android = 24", "min_android = 0"),
            base.replace("target_android = 34", "target_android = 999"),
            base.replace("target_android = 34", "target_android = 23"),
        ] {
            let cfg = parse_mobile_config(&bad).unwrap();
            assert!(
                ensure_generatable(&cfg, "android").is_err(),
                "accepted bad SDK config: {bad}"
            );
        }
    }

    #[test]
    fn closure61d_sensor_permissions_and_dedup() {
        // Body/activity sensors are declarable (the
        // bridge checks these grants), aliases dedup to
        // one manifest entry, and shared Android
        // permissions emit once.
        let cfg = parse_mobile_config(
            "[package]\nname = \"x\"\n\n[mobile]\nid = \"com.example.x\"\nplatforms = [\"android\"]\nmin_android = 24\ntarget_android = 34\n\n[mobile.permissions]\nbody_sensors = \"Show your heart rate.\"\nactivity_recognition = \"Count your steps.\"\nmic = \"Record voice notes.\"\nmicrophone = \"Record voice notes.\"\nlocation = \"Show nearby places.\"\nlocation_approximate = \"Show your city.\"\n",
        )
        .unwrap();
        assert!(ensure_generatable(&cfg, "android").is_ok());
        let manifest = android_manifest_version(&cfg, 1, "1.0");
        for perm in [
            "android.permission.BODY_SENSORS",
            "android.permission.ACTIVITY_RECOGNITION",
            "android.permission.RECORD_AUDIO",
            "android.permission.ACCESS_COARSE_LOCATION",
            "android.permission.ACCESS_FINE_LOCATION",
        ] {
            assert_eq!(manifest.matches(perm).count(), 1, "{perm} in {manifest}");
        }
        assert!(manifest.contains("android.hardware.sensor.heartrate"));
        assert!(manifest.contains("android.hardware.sensor.stepcounter"));
        // Bluetooth-keyboard attach must not recreate.
        assert!(manifest.contains("keyboardHidden|keyboard|navigation"));
    }

    #[test]
    fn closure62d_bluetooth_advertise_ios_dedup_toml_escapes() {
        // BLUETOOTH_ADVERTISE is declarable via
        // "bluetooth" (the session checks it), and
        // SIM/touchscreen config changes do not
        // recreate the activity.
        let cfg = parse_mobile_config(
            "[package]\nname = \"x\"\n\n[mobile]\nid = \"com.example.x\"\nplatforms = [\"android\", \"ios\"]\nmin_android = 24\ntarget_android = 34\n\n[mobile.permissions]\nbluetooth = \"Find and announce nearby devices.\"\nbody_sensors = \"Show your heart rate.\"\nactivity_recognition = \"Count your steps.\"\n\n[mobile.privacy]\nemail = \"Sign-in | linked=yes | shared=no | tracking=no\"\naccount_email = \"Recovery | linked=no | shared=no | tracking=yes\"\nphotos = \"Attach | linked=no | shared=no | tracking=no\"\nvideos = \"Attach | linked=yes | shared=no | tracking=no\"\n",
        )
        .unwrap();
        let manifest = android_manifest_version(&cfg, 1, "1.0");
        assert_eq!(
            manifest
                .matches("android.permission.BLUETOOTH_ADVERTISE")
                .count(),
            1
        );
        assert!(manifest.contains("navigation|touchscreen|mcc|mnc|screenSize"));
        // One NSMotionUsageDescription key, both reasons.
        let plist = ios_info_plist(&cfg);
        assert_eq!(plist.matches("NSMotionUsageDescription").count(), 1);
        assert!(plist.contains("Show your heart rate."));
        assert!(plist.contains("Count your steps."));
        // One entry per Apple data type, flags OR-ed.
        let privacy = ios_privacy_manifest(&cfg);
        assert_eq!(
            privacy
                .matches("NSPrivacyCollectedDataTypeEmailAddress")
                .count(),
            1
        );
        assert_eq!(
            privacy
                .matches("NSPrivacyCollectedDataTypePhotosorVideos")
                .count(),
            1
        );
        assert!(privacy.contains("<key>NSPrivacyTracking</key>\n    <true/>"));
        // TOML \uXXXX / \UXXXXXXXX / \b / \f decode.
        let cfg = parse_mobile_config(
            "[package]\nname = \"x\"\n\n[mobile]\nname = \"\\u0645\\u0647\\u0627\\u0645\\u064a \\U0001F600\"\nid = \"com.example.x\"\nplatforms = [\"android\"]\n",
        )
        .unwrap();
        assert_eq!(cfg.display_name, "مهامي \u{1f600}");
        assert_eq!(toml_string("\"a\\bb\\fc\""), "a\u{0008}b\u{000c}c");
        assert_eq!(
            toml_string_list("[\"\\u0645\", 'x']"),
            vec!["م".to_string(), "x".to_string()]
        );
    }

    #[test]
    fn closure63d_bluetooth_scan_location_and_config_changes() {
        // Bluetooth-only: neverForLocation asserted and
        // the legacy fine-location grant capped at 30,
        // so scan results are grantable on every API.
        let cfg = parse_mobile_config(
            "[package]\nname = \"x\"\n\n[mobile]\nid = \"com.example.x\"\nplatforms = [\"android\"]\nmin_android = 21\ntarget_android = 34\n\n[mobile.permissions]\nbluetooth = \"Find nearby devices.\"\n",
        )
        .unwrap();
        let manifest = android_manifest_version(&cfg, 1, "1.0");
        assert!(
            manifest.contains("BLUETOOTH_SCAN\" android:usesPermissionFlags=\"neverForLocation\"")
        );
        assert_eq!(
            manifest
                .matches("android.permission.ACCESS_FINE_LOCATION")
                .count(),
            1
        );
        assert!(manifest.contains("ACCESS_FINE_LOCATION\" android:maxSdkVersion=\"30\""));
        // Complete configChanges flag set.
        assert!(manifest
            .contains("smallestScreenSize|colorMode|grammaticalGender|fontWeightAdjustment"));
        // Bluetooth + location: no assertion, and the
        // location grant stays uncapped (exactly once).
        let cfg = parse_mobile_config(
            "[package]\nname = \"x\"\n\n[mobile]\nid = \"com.example.x\"\nplatforms = [\"android\"]\nmin_android = 21\ntarget_android = 34\n\n[mobile.permissions]\nbluetooth = \"Find nearby devices.\"\nlocation = \"Show where you are.\"\n",
        )
        .unwrap();
        let manifest = android_manifest_version(&cfg, 1, "1.0");
        assert!(!manifest.contains("neverForLocation"));
        assert_eq!(
            manifest
                .matches("android.permission.ACCESS_FINE_LOCATION")
                .count(),
            1
        );
        assert!(!manifest.contains("ACCESS_FINE_LOCATION\" android:maxSdkVersion"));
    }

    #[test]
    fn closure64d_background_location_needs_foreground() {
        // Background-only: refused with a named error
        // instead of an ungrantable manifest.
        let cfg = parse_mobile_config(
            "[package]\nname = \"x\"\n\n[mobile]\nid = \"com.example.x\"\nplatforms = [\"android\"]\nmin_android = 21\ntarget_android = 34\n\n[mobile.permissions]\nbackground_location = \"Track trips.\"\n",
        )
        .unwrap();
        let err = ensure_generatable(&cfg, "android").unwrap_err();
        assert!(err.message.contains("background_location"));
        // Background + foreground: generatable, both
        // grants in the manifest exactly once.
        let cfg = parse_mobile_config(
            "[package]\nname = \"x\"\n\n[mobile]\nid = \"com.example.x\"\nplatforms = [\"android\"]\nmin_android = 21\ntarget_android = 34\n\n[mobile.permissions]\nlocation = \"Show where you are.\"\nbackground_location = \"Track trips.\"\n",
        )
        .unwrap();
        assert!(ensure_generatable(&cfg, "android").is_ok());
        let manifest = android_manifest_version(&cfg, 1, "1.0");
        assert_eq!(
            manifest
                .matches("android.permission.ACCESS_BACKGROUND_LOCATION")
                .count(),
            1
        );
        assert_eq!(
            manifest
                .matches("android.permission.ACCESS_FINE_LOCATION")
                .count(),
            1
        );
    }

    #[test]
    fn closure68d_display_icon_min_ios_validation() {
        // Blank display name: refused at generation
        // (was a blank launcher label, no error).
        let cfg = parse_mobile_config(
            "[package]\nname = \"x\"\n\n[mobile]\nname = \"   \"\nid = \"com.example.x\"\nplatforms = [\"android\", \"ios\"]\nmin_android = 24\ntarget_android = 34\nmin_ios = \"15.0\"\n",
        )
        .unwrap();
        assert!(ensure_generatable(&cfg, "android").is_err());
        assert!(ensure_generatable(&cfg, "ios").is_err());
        // Declared-but-invalid icon colour: refused
        // (was silently replaced by a derived colour);
        // a valid one and an absent one pass.
        let cfg = parse_mobile_config(
            "[package]\nname = \"x\"\n\n[mobile]\nid = \"com.example.x\"\nplatforms = [\"android\"]\nmin_android = 24\ntarget_android = 34\nicon_color = \"red\"\n",
        )
        .unwrap();
        let err = ensure_generatable(&cfg, "android").unwrap_err();
        assert!(err.message.contains("icon_color"));
        let cfg = parse_mobile_config(
            "[package]\nname = \"x\"\n\n[mobile]\nid = \"com.example.x\"\nplatforms = [\"android\"]\nmin_android = 24\ntarget_android = 34\nicon_color = \"#1565C0\"\n",
        )
        .unwrap();
        assert!(ensure_generatable(&cfg, "android").is_ok());
        // min_ios garbage: iOS generation refused (was
        // a plist with MinimumOSVersion "banana").
        let cfg = parse_mobile_config(
            "[package]\nname = \"x\"\n\n[mobile]\nid = \"com.example.x\"\nplatforms = [\"ios\"]\nmin_ios = \"banana\"\n\n[mobile.privacy]\nemail = \"account | linked=yes | shared=no | tracking=no\"\n",
        )
        .unwrap();
        let err = ensure_generatable(&cfg, "ios").unwrap_err();
        assert!(err.message.contains("min_ios"));
    }

    #[test]
    fn closure54d_show_command_and_zip_safety() {
        // Byte 300 inside a multi-byte char must not panic.
        let arg = "م".repeat(200);
        let shown = show_command(Path::new("tool"), &[arg]);
        assert!(shown.len() <= 304);
        // Traversal entry names are refused on read.
        let archive = zip_write_stored(&[("../evil".to_string(), b"x".to_vec())]);
        assert!(zip_read_entries(&archive).is_err());
        let archive = zip_write_stored(&[("/abs".to_string(), b"x".to_vec())]);
        assert!(zip_read_entries(&archive).is_err());
        // Inflate refuses output past the declared length
        // during decompression, not only at the end.
        let hex = "8b740d53c8cd4fcacc4955482acdcc4951c8cc4bcb492c495528492d2ed153881c951e95a69634032313330b2b1b3b072717370f2f1fbf80a090b088a898b884a494b48cac9cbc82a292b28aaa9aba86a696b68eae9ebe81a191b189a999b985a595b58dad9dbd83a393b38bab9bbb87a797b78faf9f7f4060507048685878446454744c6c5c7c426252724a6a5a7a466656764e6e5e7e4161517149695979456555754d6d5d7d436353734b6b5b7b476757774f6f5fff848993264f993a6dfa8c99b366cf993b6ffe82858b162f59ba6cf98a95ab56af59bb6efd868d9b366fd9ba6dfb8e9dbb76efd9bb6fff8183870e1f397aecf88993a74e9f397beefc858b972e5fb97aedfa8d9bb76edfb97beffe83878f1e3f79faecf98b97af5ebf79fbeefd878f9f3e7ff9faedfb8f9fbf7efff9fbef3f00";
        let compressed: Vec<u8> = (0..hex.len())
            .step_by(2)
            .map(|i| u8::from_str_radix(&hex[i..i + 2], 16).unwrap())
            .collect();
        assert!(inflate(&compressed, 10).is_err());
    }
}
