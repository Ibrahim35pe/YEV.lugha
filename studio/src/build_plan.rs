//! Signing/build decision layer for Studio (closure
//! batch 15): given the target platform, profile and
//! what signing material the developer *has* (never the
//! secrets themselves — a request carrying a password or
//! private-key field is refused), decide the artifact,
//! the signing mode, the ordered build steps with the
//! real commands, and name every blocker before a build
//! is attempted. This is a decision layer only: it runs
//! nothing, reads no keystore and stores nothing. The
//! actual builds stay with `scripts/build_android.py`,
//! `scripts/build_android_app.py` and `yevc build`;
//! iOS signing/building still needs a Mac with Xcode
//! (named as a blocker, never simulated).

use crate::json::{self, Json};

fn str_field<'a>(obj: &'a Json, key: &str) -> Option<&'a str> {
    obj.get(key).and_then(Json::as_str)
}

fn bool_field(obj: &Json, key: &str) -> bool {
    matches!(obj.get(key), Some(Json::Bool(true)))
}

fn num_field(obj: &Json, key: &str) -> Option<f64> {
    match obj.get(key) {
        Some(Json::Num(n)) => Some(*n),
        _ => None,
    }
}

/// Refuse any field that looks like secret material,
/// anywhere in the request object.
fn secret_field(value: &Json) -> Option<String> {
    match value {
        Json::Obj(pairs) => {
            for (key, inner) in pairs {
                let lowered = key.to_ascii_lowercase();
                if lowered.contains("password")
                    || lowered.contains("passwd")
                    || lowered.contains("private_key")
                    || lowered.contains("privatekey")
                    || lowered.contains("secret")
                    || lowered == "token"
                    || lowered.contains("keystore_password")
                {
                    return Some(key.clone());
                }
                if let Some(found) = secret_field(inner) {
                    return Some(found);
                }
            }
            None
        }
        Json::Arr(items) => items.iter().find_map(secret_field),
        _ => None,
    }
}

fn valid_application_id(id: &str) -> bool {
    let parts: Vec<&str> = id.split('.').collect();
    parts.len() >= 2
        && parts.iter().all(|part| {
            !part.is_empty()
                && part
                    .chars()
                    .next()
                    .is_some_and(|c| c.is_ascii_alphabetic() || c == '_')
                && part.chars().all(|c| c.is_ascii_alphanumeric() || c == '_')
        })
}

fn valid_version_name(name: &str) -> bool {
    !name.is_empty()
        && name.len() <= 32
        && name
            .chars()
            .all(|c| c.is_ascii_alphanumeric() || matches!(c, '.' | '-' | '+'))
}

struct Plan {
    blockers: Vec<(String, String)>,
    warnings: Vec<String>,
    steps: Vec<(String, String, String)>,
    artifacts: Vec<String>,
}

impl Plan {
    fn block(&mut self, code: &str, message: &str) {
        self.blockers.push((code.to_string(), message.to_string()));
    }
    fn warn(&mut self, message: &str) {
        self.warnings.push(message.to_string());
    }
    fn step(&mut self, id: &str, title: &str, command: &str) {
        self.steps
            .push((id.to_string(), title.to_string(), command.to_string()));
    }
}

/// Decide a build/signing plan from the request JSON.
/// Returns the response JSON, or an error message for a
/// malformed request (unknown enum, secret field).
pub fn decide(request: &Json) -> Result<String, String> {
    if let Some(field) = secret_field(request) {
        return Err(format!(
            "field `{field}` looks like secret material; the build-plan \
             decision layer never accepts passwords or private keys — \
             pass only whether the material is present"
        ));
    }
    let platform = str_field(request, "platform").unwrap_or("desktop");
    if !matches!(platform, "android" | "ios" | "desktop") {
        return Err(format!(
            "platform must be android|ios|desktop, got `{platform}`"
        ));
    }
    let profile = str_field(request, "profile").unwrap_or("debug");
    if !matches!(profile, "debug" | "release") {
        return Err(format!("profile must be debug|release, got `{profile}`"));
    }
    let host_os = str_field(request, "host_os").unwrap_or("linux");
    if !matches!(host_os, "linux" | "macos" | "windows") {
        return Err(format!(
            "host_os must be linux|macos|windows, got `{host_os}`"
        ));
    }
    let signing = request.get("signing").cloned().unwrap_or(Json::Null);
    let requested_mode = str_field(&signing, "mode").unwrap_or("auto");
    if !matches!(
        requested_mode,
        "auto" | "debug" | "release-keystore" | "play" | "automatic" | "manual" | "none"
    ) {
        return Err(format!("unknown signing mode `{requested_mode}`"));
    }
    let version_code = num_field(request, "version_code").unwrap_or(1.0);
    let version_name = str_field(request, "version_name").unwrap_or("1.0.0");
    let application_id = str_field(request, "application_id").unwrap_or("");

    let mut plan = Plan {
        blockers: Vec::new(),
        warnings: Vec::new(),
        steps: Vec::new(),
        artifacts: Vec::new(),
    };
    if version_code < 1.0 || version_code.fract() != 0.0 {
        plan.block(
            "version-code",
            "version_code must be a positive integer and increase for every store upload",
        );
    }
    if !valid_version_name(version_name) {
        plan.block(
            "version-name",
            "version_name must be 1-32 chars of letters, digits, '.', '-' or '+'",
        );
    }
    if platform != "desktop" && !application_id.is_empty() && !valid_application_id(application_id)
    {
        plan.block(
            "application-id",
            "application_id / bundle id must be reverse-domain form (com.example.app)",
        );
    }

    let artifact;
    let signing_mode;
    match platform {
        "android" => {
            let want = str_field(request, "artifact").unwrap_or(if profile == "release" {
                "aab"
            } else {
                "apk"
            });
            if !matches!(want, "apk" | "aab") {
                return Err(format!("android artifact must be apk|aab, got `{want}`"));
            }
            artifact = want.to_string();
            if !bool_field(request, "sdk_present") {
                plan.block(
                    "android-sdk",
                    "Android SDK not present: install it (ANDROID_HOME) before building",
                );
            }
            if !bool_field(request, "ndk_present") {
                plan.block(
                    "android-ndk",
                    "Android NDK not present: native YEV libraries are built per ABI with the NDK clang",
                );
            }
            if artifact == "aab" && !bool_field(request, "bundletool_present") {
                plan.block(
                    "bundletool",
                    "AAB output needs bundletool (BUNDLETOOL_JAR); without it build an APK instead",
                );
            }
            signing_mode = if profile == "debug" {
                if requested_mode != "auto" && requested_mode != "debug" {
                    plan.warn(
                        "debug profile always signs with the stable debug key; the requested signing mode is ignored",
                    );
                }
                "debug-key".to_string()
            } else {
                match requested_mode {
                    "debug" => {
                        plan.block(
                            "debug-key-release",
                            "a release build must not ship with the debug key; create a release keystore",
                        );
                        "debug-key".to_string()
                    }
                    "play" => "play-app-signing".to_string(),
                    _ => "release-keystore".to_string(),
                }
            };
            if profile == "release" {
                if !bool_field(&signing, "keystore_present") {
                    plan.block(
                        "release-keystore",
                        "no release keystore present: create one with keytool and pass --keystore / YEV_KEYSTORE (the password stays with you, never in Studio)",
                    );
                }
                if !bool_field(&signing, "alias_present") {
                    plan.block(
                        "key-alias",
                        "release keystore alias not confirmed present in the keystore",
                    );
                }
                if signing_mode == "play-app-signing" {
                    plan.warn(
                        "Play App Signing: the keystore you upload with is the upload key; Google holds the app signing key — losing the upload key needs a Play Console reset",
                    );
                } else if artifact == "aab" {
                    plan.warn(
                        "an AAB uploaded to Play will be re-signed by Play App Signing unless you opted out; keep the upload keystore backed up off-device",
                    );
                }
                plan.warn(
                    "back up the release keystore and its password off-device: losing it means the app can never be updated under the same identity",
                );
            }
            plan.step("check", "Type-check the program", "yevc check main.yev");
            plan.step(
                "native",
                "Emit and compile native libraries per ABI (arm64-v8a, x86_64)",
                "yevc emit-asm-aarch64 / emit-asm + NDK clang -shared (done by the build script)",
            );
            if artifact == "aab" {
                plan.step(
                    "bundle",
                    "Build signed APK + AAB (reproducible, verified)",
                    "python3 scripts/build_android_app.py --keystore <release.keystore>",
                );
                plan.artifacts.push("app-release.aab".to_string());
                plan.artifacts.push("app-release.apk".to_string());
            } else if profile == "release" {
                plan.step(
                    "apk",
                    "Build signed release APK (zipalign + apksigner, verified)",
                    "python3 scripts/build_android.py main.yev app-release.apk --keystore <release.keystore>",
                );
                plan.artifacts.push("app-release.apk".to_string());
            } else {
                plan.step(
                    "apk",
                    "Build debug APK with the stable debug key",
                    "python3 scripts/build_android.py main.yev app-debug.apk",
                );
                plan.artifacts.push("app-debug.apk".to_string());
            }
            plan.step(
                "verify",
                "Verify the signature before installing or uploading",
                "apksigner verify <artifact>",
            );
        }
        "ios" => {
            let want = str_field(request, "artifact").unwrap_or("ipa");
            if !matches!(want, "ipa" | "app") {
                return Err(format!("ios artifact must be ipa|app, got `{want}`"));
            }
            artifact = want.to_string();
            if host_os != "macos" {
                plan.block(
                    "macos-host",
                    "iOS building and signing need a Mac: this host cannot produce a signed .ipa (decision only, no simulation)",
                );
            }
            if !bool_field(request, "xcode_present") {
                plan.block("xcode", "Xcode not present on the build Mac");
            }
            signing_mode = match requested_mode {
                "manual" => "manual".to_string(),
                "none" if profile == "debug" => {
                    plan.warn(
                        "an unsigned .app runs only in the simulator; a device needs a development team",
                    );
                    "none".to_string()
                }
                _ => "automatic".to_string(),
            };
            if signing_mode == "automatic" && !bool_field(&signing, "team_present") {
                plan.block(
                    "apple-team",
                    "automatic signing needs an Apple Developer team id configured in Xcode",
                );
            }
            if signing_mode == "manual" {
                if !bool_field(&signing, "certificate_present") {
                    plan.block(
                        "ios-certificate",
                        "manual signing needs a signing certificate in the Mac keychain",
                    );
                }
                if !bool_field(&signing, "provisioning_present") {
                    plan.block(
                        "provisioning-profile",
                        "manual signing needs a provisioning profile matching the bundle id",
                    );
                }
            }
            if profile == "release" && signing_mode == "none" {
                plan.block(
                    "unsigned-release",
                    "a release .ipa must be signed with a distribution certificate",
                );
            }
            plan.step("check", "Type-check the program", "yevc check main.yev");
            plan.step(
                "archive",
                "Archive on the Mac (Xcode, signing as decided above)",
                "xcodebuild archive (on macOS with Xcode)",
            );
            plan.step(
                "export",
                "Export the signed artifact",
                "xcodebuild -exportArchive (on macOS with Xcode)",
            );
            plan.artifacts.push(if artifact == "ipa" {
                "app.ipa".to_string()
            } else {
                "app.app".to_string()
            });
        }
        _ => {
            let want = str_field(request, "artifact").unwrap_or("binary");
            if want != "binary" {
                return Err(format!("desktop artifact must be binary, got `{want}`"));
            }
            artifact = want.to_string();
            signing_mode = "none".to_string();
            if requested_mode != "auto" && requested_mode != "none" {
                plan.warn("desktop binaries are not signed by the YEV toolchain; the requested signing mode is ignored");
            }
            plan.step("check", "Type-check the program", "yevc check main.yev");
            plan.step(
                "build",
                "Build the native binary",
                "yevc build main.yev -o program",
            );
            plan.artifacts.push("program".to_string());
        }
    }

    let blockers = plan
        .blockers
        .iter()
        .map(|(code, message)| {
            format!(
                "{{\"code\":{},\"message\":{}}}",
                json::quoted(code),
                json::quoted(message)
            )
        })
        .collect::<Vec<_>>()
        .join(",");
    let warnings = plan
        .warnings
        .iter()
        .map(|w| json::quoted(w))
        .collect::<Vec<_>>()
        .join(",");
    let steps = plan
        .steps
        .iter()
        .map(|(id, title, command)| {
            format!(
                "{{\"id\":{},\"title\":{},\"command\":{}}}",
                json::quoted(id),
                json::quoted(title),
                json::quoted(command)
            )
        })
        .collect::<Vec<_>>()
        .join(",");
    let artifacts = plan
        .artifacts
        .iter()
        .map(|a| json::quoted(a))
        .collect::<Vec<_>>()
        .join(",");
    Ok(format!(
        "{{\"ok\":true,\"ready\":{},\"platform\":{},\"profile\":{},\"artifact\":{},\
         \"signing_mode\":{},\"version_code\":{},\"version_name\":{},\
         \"blockers\":[{}],\"warnings\":[{}],\"steps\":[{}],\"artifacts\":[{}]}}\n",
        plan.blockers.is_empty(),
        json::quoted(platform),
        json::quoted(profile),
        json::quoted(&artifact),
        json::quoted(&signing_mode),
        version_code as i64,
        json::quoted(version_name),
        blockers,
        warnings,
        steps,
        artifacts
    ))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn plan(body: &str) -> String {
        decide(&json::parse(body).unwrap()).unwrap()
    }

    #[test]
    fn android_release_without_keystore_is_blocked() {
        let out = plan(
            r#"{"platform":"android","profile":"release",
                "sdk_present":true,"ndk_present":true,
                "bundletool_present":true}"#,
        );
        assert!(out.contains("\"ready\":false"));
        assert!(out.contains("release-keystore"));
        assert!(out.contains("\"artifact\":\"aab\""));
    }

    #[test]
    fn android_debug_is_ready_with_debug_key() {
        let out = plan(
            r#"{"platform":"android","profile":"debug",
                "sdk_present":true,"ndk_present":true}"#,
        );
        assert!(out.contains("\"ready\":true"));
        assert!(out.contains("\"signing_mode\":\"debug-key\""));
    }

    #[test]
    fn ios_on_linux_is_blocked_not_simulated() {
        let out = plan(r#"{"platform":"ios","profile":"release","host_os":"linux"}"#);
        assert!(out.contains("macos-host"));
        assert!(out.contains("\"ready\":false"));
    }

    #[test]
    fn secret_fields_are_refused() {
        let err = decide(
            &json::parse(r#"{"platform":"android","signing":{"keystore_password":"x"}}"#).unwrap(),
        )
        .unwrap_err();
        assert!(err.contains("never accepts passwords"));
    }
}
