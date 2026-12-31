#!/usr/bin/env python3
"""Build an installable Android APK from a YEV Studio app.

Usage:
  studio/scripts/build-apk.sh <file.yev> "<app name>" [options]
  python3 studio/scripts/build_apk.py <file.yev> "<app name>" [options]

Options:
  --out-dir DIR       where the APK goes
                      (default: ~/workspace/yev-studio-apk)
  --slug NAME         ascii file/package slug, e.g. nabdh
                      (default: slugified app name, else the
                      source file stem, else "app")
  --package ID        Android application id
                      (default: com.yev.studio.<slug with _>)
  --version-name X    default 1.0.0
  --version-code N    default 1
  --min-sdk N         default 23, target SDK is 34
  --icon-color #RRGGBB  generated launcher icon colour
                        (default: the app accent colour)
  --accent #RRGGBB      app identity accent colour
  --accent2 #RRGGBB     app identity second accent
  --icon-style NAME     identity motif: pulse, cart, sun,
                        coin, book, heart, media, awning,
                        star, leaf or wave (default:
                        derived from the app identity/name,
                        so every app gets its own launcher
                        icon, never a uniform mark)
  --keystore PATH     release keystore; needs
                      YEV_KEYSTORE_PASSWORD and YEV_KEY_ALIAS
                      in the environment (never flags).
                      Without it a stable debug keystore at
                      studio/scripts/debug.keystore is reused
                      so rebuilds install over the previous
                      APK. Debug-signed APKs are for direct
                      install/testing, not store publishing.
  --icon-png PATH     custom launcher icon PNG (512x512
                      recommended); without it a vector
                      icon in the accent colour is made
  --permission NAME=REASON
                      declare a mobile permission with
                      its user-facing reason (repeatable),
                      e.g. internet="Fetch live weather"
  --privacy-note TEXT app_data privacy inventory line
                      (default: data stays on device)
  --keep-work         keep the generated project directory
  --no-host-test      skip running the generated entry on host
  --json              also print a JSON result object last

Accepted source shapes:
  1. Studio preview apps: `struct UiApp`, `ui_screen` /
     `ui_add_*` stub functions and `fn build_ui(&mut UiApp)`.
     The stubs are replaced (in the generated copy only; the
     original file is never modified) by a collector, and a
     real Android adapter is appended: widgets render at
     their authored 360x640 design coordinates with the
     Studio preview's dark navy identity, cards and
     gradients, directly on a persistent gfx canvas (text
     cache survives frames; unchanged state re-renders
     nothing) through the existing
     android/yev_android_bridge.c + Java shim pipeline
     (`yevc mobile build`). Bottom navigation buttons
     (y >= 560) become the bottom bar with full labels and
     icons. Buttons act for real where the shape allows:
     add opens the form screen, save adds the typed row to
     the list screen, chips filter rows, search filters,
     checkboxes/sliders/text fields edit state, export
     shares, import picks a file; state persists through
     the bridge secure backup (Android Keystore). An app
     that declares ui_live_source/ui_live_field in build_ui
     additionally links std/live_api.yev: its refresh
     button fetches the HTTPS JSON endpoint on a spawned
     task inside the phone UI and re-renders the {key}
     labels from the real response (loading/error states
     in {live_status}); build-time preview values seed the
     first frame only.
  2. Full mobile apps that already define all 28
     `yev_android_*` contract functions: built as-is
     (relative imports are re-based to the generated copy).

Anything else is refused with a named error instead of
silently packaging the default template app that
`yevc mobile build` would otherwise inject.

Outputs (in --out-dir): <slug>.apk plus the SBOM/privacy
JSON files `yevc mobile build` writes beside it. The script
verifies the APK with apksigner and reads it back with
aapt2 dump badging before reporting success.

Exit codes: 0 ok, 2 usage/input, 3 unsupported source shape,
4 toolchain missing/stale, 5 build or verification failed.
Final stdout lines are machine-readable: APK=..., plus a
JSON object when --json is given.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(SCRIPT_DIR))
CONTRACT = [
    "yev_android_create", "yev_android_resize",
    "yev_android_lifecycle", "yev_android_touch",
    "yev_android_key", "yev_android_text",
    "yev_android_permission_result", "yev_android_deep_link",
    "yev_android_frame", "yev_android_state_info",
    "yev_android_os_settings", "yev_android_permission_state",
    "yev_android_a11y_tree", "yev_android_a11y_action",
    "yev_android_a11y_set_text",
    "yev_android_poll_announcement",
    "yev_android_haptic_pattern", "yev_android_share_text",
    "yev_android_file_result", "yev_android_shared_text",
    "yev_android_secure_payload", "yev_android_secure_restore",
    "yev_android_secure_result", "yev_android_sensors_wanted",
    "yev_android_sensor_capabilities",
    "yev_android_sensor_status", "yev_android_adapter_facts",
    "yev_android_sensor_event",
]
UI_STUBS = [
    "ui_screen", "ui_add_panel", "ui_add_label",
    "ui_add_button", "ui_add_textfield", "ui_add_checkbox",
    "ui_add_slider", "ui_add_progress",
    "ui_live_source", "ui_live_button", "ui_live_field",
]


class Fail(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def run(cmd, cwd=None, env=None, capture=False):
    print("+", " ".join(cmd), flush=True)
    if env is None:
        env = dict(os.environ)
        # apksigner/aapt2 wrappers exec `java`; the local JDK
        # under ~/Android is not on PATH by default.
        import glob as glob_mod
        for jdk_bin in sorted(glob_mod.glob(os.path.expanduser(
                "~/Android/jdk*/bin"))):
            if os.path.isfile(os.path.join(jdk_bin, "java")):
                env["PATH"] = (jdk_bin + ":"
                               + env.get("PATH", ""))
                env.setdefault("JAVA_HOME",
                               os.path.dirname(jdk_bin))
                break
    result = subprocess.run(
        cmd, cwd=cwd, env=env,
        stdout=subprocess.PIPE if capture else None,
        stderr=subprocess.STDOUT if capture else None,
        text=True)
    if capture:
        print(result.stdout, end="")
    if result.returncode != 0:
        raise Fail(5, f"command failed ({result.returncode}): "
                      f"{' '.join(cmd)}")
    return result.stdout if capture else ""


def yev_escape(s):
    return (s.replace("\\", "\\\\").replace('"', '\\"')
             .replace("\n", "\\n").replace("\r", "\\r")
             .replace("\t", "\\t"))


def toml_escape(s):
    return json.dumps(s, ensure_ascii=False)


def slugify(text):
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    slug = re.sub(r"-+", "-", slug)
    if slug and not slug[0].isalpha():
        slug = "app-" + slug
    return slug


def find_block(src, start):
    """Return (block_start, block_end) of the brace block that
    starts at the first '{' at/after start, skipping strings
    and // comments. block_end is just past the closing '}'."""
    i = src.index("{", start)
    depth = 0
    while i < len(src):
        c = src[i]
        if c == '"':
            i += 1
            while i < len(src) and src[i] != '"':
                if src[i] == "\\":
                    i += 1
                i += 1
        elif c == "/" and src[i:i + 2] == "//":
            while i < len(src) and src[i] != "\n":
                i += 1
            continue
        elif c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return i, i + 1
        i += 1
    raise Fail(3, "unbalanced braces while transforming source")


def replace_decl(src, pattern, replacement):
    """Replace one top-level declaration (struct/fn) whose
    header matches pattern; returns (new_src, replaced?)."""
    m = re.search(pattern, src, re.M)
    if not m:
        return src, False
    _, end = find_block(src, m.start())
    return src[:m.start()] + replacement + src[end:], True


WRAPPERS = r'''
// ---- generated contract wrappers (build_apk.py) ----
// The renderer itself is std/studio_ui.yev, written in
// YEV; these thin wrappers only connect the Android
// bridge contract to it and hand it the collected design.
fn yev_android_create(state_path: &String, w_dp: Int,
                      h_dp: Int, density_milli: Int,
                      rtl: Int,
                      system_dark: Int) -> StudioAndroidApp {
    var collected = studio_ui_new();
    let _built = build_ui(&mut collected);
    var app = studio_android_create(
        &"__APP_NAME__", collected, state_path, w_dp, h_dp,
        density_milli, rtl, system_dark);
    studio_set_identity(&mut app, __ACCENT__, __ACCENT2__,
                        __ICON_STYLE__);
    // __LIVE_SEEDS__
    return app;
}
fn yev_android_poll_flags(app: &mut StudioAndroidApp)
    -> Int {
    // Bridge loop poll (weak symbol in the bridge): live
    // apps apply spawned-fetch results here; other apps
    // only stop a stray animation loop.
    return __LIVE_POLL__(app);
}
fn yev_android_resize(app: &mut StudioAndroidApp, w_dp: Int,
                      h_dp: Int, density_milli: Int) -> Int {
    return studio_android_resize(app, w_dp, h_dp,
                                 density_milli);
}
fn yev_android_touch(app: &mut StudioAndroidApp,
                     action: Int, x_dp: Int,
                     y_dp: Int) -> Int {
    return studio_android_touch(app, action, x_dp, y_dp);
}
fn yev_android_key(app: &mut StudioAndroidApp,
                   code: Int) -> Int {
    return studio_android_key(app, code);
}
fn yev_android_text(app: &mut StudioAndroidApp,
                    text: &String) -> Int {
    return studio_android_text(app, text);
}
fn yev_android_lifecycle(app: &mut StudioAndroidApp,
                         event: Int) -> Int {
    return studio_android_lifecycle(app, event);
}
fn yev_android_permission_result(app: &mut StudioAndroidApp,
                                 granted: Int) -> Int {
    return studio_android_permission_result(app, granted);
}
fn yev_android_permission_state(app: &mut StudioAndroidApp,
                                granted: Int) -> Int {
    return studio_android_permission_state(app, granted);
}
fn yev_android_deep_link(app: &mut StudioAndroidApp,
                         uri: &String) -> Int {
    return studio_android_deep_link(app, uri);
}
fn yev_android_frame(app: &mut StudioAndroidApp, w_px: Int,
                     h_px: Int) -> List<Int> {
    __LIVE_FRAME_POLL__
    return studio_android_frame(app, w_px, h_px);
}
fn yev_android_state_info(app: &StudioAndroidApp) -> Int {
    return studio_android_state_info(app);
}
fn yev_android_semantics(app: &mut StudioAndroidApp)
    -> String {
    return studio_android_semantics(app);
}
fn yev_android_os_settings(app: &mut StudioAndroidApp,
                           font_scale_milli: Int,
                           safe_l: Int, safe_t: Int,
                           safe_r: Int, safe_b: Int,
                           os_bits: Int) -> Int {
    return studio_android_os_settings(
        app, font_scale_milli, safe_l, safe_t, safe_r,
        safe_b, os_bits);
}
fn yev_android_a11y_tree(app: &mut StudioAndroidApp)
    -> String {
    return studio_android_a11y_tree(app);
}
fn yev_android_a11y_action(app: &mut StudioAndroidApp,
                           index: Int, action: Int) -> Int {
    return studio_android_a11y_action(app, index, action);
}
fn yev_android_a11y_set_text(app: &mut StudioAndroidApp,
                             index: Int,
                             text: &String) -> Int {
    return studio_android_a11y_set_text(app, index, text);
}
fn yev_android_poll_announcement(app: &mut StudioAndroidApp)
    -> String {
    return studio_android_poll_announcement(app);
}
fn yev_android_haptic_pattern(app: &StudioAndroidApp)
    -> Int {
    return studio_android_haptic_pattern(app);
}
fn yev_android_share_text(app: &StudioAndroidApp) -> String {
    return studio_android_share_text(app);
}
fn yev_android_file_result(app: &mut StudioAndroidApp,
                           op: Int, outcome: Int,
                           text: &String) -> Int {
    return studio_android_file_result(app, op, outcome,
                                      text);
}
fn yev_android_shared_text(app: &mut StudioAndroidApp,
                           text: &String) -> Int {
    return studio_android_shared_text(app, text);
}
fn yev_android_secure_payload(app: &StudioAndroidApp)
    -> String {
    return studio_android_secure_payload(app);
}
fn yev_android_secure_restore(app: &mut StudioAndroidApp,
                              payload: &String) -> Int {
    return studio_android_secure_restore(app, payload);
}
fn yev_android_secure_result(app: &mut StudioAndroidApp,
                             op: Int, outcome: Int) -> Int {
    return studio_android_secure_result(app, op, outcome);
}
fn yev_android_sensors_wanted(app: &StudioAndroidApp)
    -> Int {
    return studio_android_sensors_wanted(app);
}
fn yev_android_sensor_capabilities(
    app: &mut StudioAndroidApp, mask: Int) -> Int {
    return studio_android_sensor_capabilities(app, mask);
}
fn yev_android_sensor_status(app: &mut StudioAndroidApp,
                             sensor_type: Int,
                             outcome: Int) -> Int {
    return studio_android_sensor_status(app, sensor_type,
                                        outcome);
}
fn yev_android_adapter_facts(app: &mut StudioAndroidApp,
                             facts: Int, gles_milli: Int,
                             sdk: Int) -> Int {
    return studio_android_adapter_facts(app, facts,
                                        gles_milli, sdk);
}
fn yev_android_sensor_event(app: &mut StudioAndroidApp,
                            sensor_type: Int, x: Int,
                            y: Int, z: Int) -> Int {
    return studio_android_sensor_event(app, sensor_type, x,
                                       y, z);
}

// Host self-test (never called on Android).
fn main() -> Int {
    var app = yev_android_create(&"", 360, 640, 1000, 1, 0);
    println("studio-apk screens: "
        + to_string(app.collected.screens));
    println("studio-apk widgets: "
        + to_string(app.collected.widgets));
    let frame = yev_android_frame(&mut app, 360, 640);
    println("studio-apk frame pixels: "
        + to_string(frame.len()));
    let tree = yev_android_a11y_tree(&mut app);
    println("studio-apk a11y bytes: "
        + to_string(tree.len()));
    if app.collected.screens == 0
        || app.collected.widgets == 0
        || frame.len() != 360 * 640
        || tree.len() == 0 {
        println("studio-apk self-test FAILED");
        return 1;
    }
    println("studio-apk self-test ok");
    return 0;
}
'''


def rebase_imports(src, original_dir, generated_dir):
    """Rewrite relative imports so they still resolve from
    the generated entry location. Returns (src, resolved
    absolute import targets)."""
    targets = []

    def repl(m):
        rel = m.group(1)
        target = os.path.normpath(os.path.join(original_dir, rel))
        targets.append(target)
        if os.path.isfile(target):
            new_rel = os.path.relpath(target, generated_dir)
            return f'import "{new_rel}";'
        return m.group(0)

    src = re.sub(r'import\s+"([^"]+)"\s*;', repl, src)
    return src, targets


def generate_entry(src, app_name, original_dir, generated_dir,
                   identity=(0, 0, -1)):
    """Return (generated_source, shape) or raise Fail(3)."""
    defined = [name for name in CONTRACT
               if re.search(rf"^fn\s+{name}\s*\(", src, re.M)]
    if len(defined) == len(CONTRACT):
        out, _ = rebase_imports(src, original_dir, generated_dir)
        return out, "contract"
    if defined:
        missing = [n for n in CONTRACT if n not in defined]
        raise Fail(3, "source defines only part of the "
                      "yev_android_* contract; missing: "
                      + ", ".join(missing))
    if re.search(r"\bstudio_\w+\s*\(|struct\s+StudioAndroidApp",
                 src):
        raise Fail(3, "source already uses studio_* names "
                      "reserved by the generated adapter")
    has_ui_app = re.search(r"^struct\s+UiApp\s*\{", src, re.M)
    has_build_ui = re.search(
        r"^fn\s+build_ui\s*\(\s*app\s*:\s*&mut\s+UiApp\s*\)",
        src, re.M)
    has_ui_calls = re.search(r"\bui_(screen|add_\w+)\s*\(", src)
    if not (has_ui_app and has_build_ui and has_ui_calls):
        raise Fail(
            3, "unsupported source shape: expected either all "
               "28 yev_android_* contract functions, or a "
               "studio preview app (struct UiApp + ui_screen/"
               "ui_add_* + fn build_ui(&mut UiApp)). Refusing "
               "to package the default template app instead "
               "of your app.")
    out = src
    # Remove the original stubs and UiApp struct: the real
    # collector and renderer live in std/studio_ui.yev
    # (written in YEV) and are imported below.
    for stub in UI_STUBS:
        out, _ = replace_decl(out, rf"^fn\s+{stub}\s*\(", "")
    out, _ = replace_decl(out, r"^struct\s+UiApp\s*\{", "")
    out = re.sub(r"UiApp\s*\{\s*widgets\s*:\s*0\s*,"
                 r"\s*screens\s*:\s*0\s*,?\s*\}",
                 "studio_ui_new()", out)
    out = re.sub(r"^fn\s+main\s*\(", "fn studio_host_main(",
                 out, count=1, flags=re.M)
    out, targets = rebase_imports(out, original_dir,
                                  generated_dir)
    gfx_lib = os.path.join(REPO, "std", "studio_ui.yev")
    header = (f"// Generated by studio/scripts/build_apk.py "
              f"from {os.path.basename(original_dir)} app "
              f"source; do not edit.\n")
    if os.path.normpath(gfx_lib) not in targets:
        rel = os.path.relpath(gfx_lib, generated_dir)
        header += f'import "{rel}";\n'
    # Live-data apps (ui_live_source in build_ui) also link
    # std/live_api.yev -- the spawned HTTPS fetch and result
    # application. Apps without a live source do not link
    # the TLS stack at all.
    live = "ui_live_source" in src
    if live:
        live_lib = os.path.join(REPO, "std", "live_api.yev")
        if os.path.normpath(live_lib) not in targets:
            rel = os.path.relpath(live_lib, generated_dir)
            header += f'import "{rel}";\n'
    adapter = WRAPPERS.replace("__APP_NAME__",
                              yev_escape(app_name))
    adapter = adapter.replace("__ACCENT__", str(identity[0]))
    adapter = adapter.replace("__ACCENT2__", str(identity[1]))
    adapter = adapter.replace("__ICON_STYLE__",
                              str(identity[2]))
    adapter = adapter.replace(
        "__LIVE_POLL__",
        "live_poll" if live else "studio_android_poll_flags")
    adapter = adapter.replace(
        "__LIVE_FRAME_POLL__",
        "let _live_flags = live_poll(app);" if live else "")
    return header + out + "\n" + adapter, "studio-ui"


def live_keys_of(src):
    """{key} placeholders bound to live fields, in
    declaration order. Their templates must survive into
    the APK (a live refresh re-renders them), so preview
    substitution seeds them instead of baking them in."""
    return re.findall(
        r'ui_live_field\s*\([^)]*?&"([A-Za-z0-9_]+)"', src,
        re.S)


def find_yevc():
    yevc = os.environ.get("YEVC") or os.path.join(
        REPO, "target", "debug", "yevc")
    if not os.path.isfile(yevc):
        raise Fail(4, f"yevc not found at {yevc}; build it "
                      f"first (cargo build in {REPO}) or set "
                      f"YEVC")
    # Same stale-yevc gate as the mobile pipeline: yevc
    # embeds runtime/*.s, so it must be newer than them and
    # than src/codegen*.rs.
    import glob as glob_mod
    sources = sorted(glob_mod.glob(
        os.path.join(REPO, "runtime", "*.s")))
    sources += sorted(glob_mod.glob(
        os.path.join(REPO, "src", "codegen*.rs")))
    yevc_mtime = os.path.getmtime(yevc)
    stale = [p for p in sources
             if os.path.getmtime(p) >= yevc_mtime]
    if stale:
        cargo = shutil.which("cargo") or os.path.expanduser(
            "~/.cargo/bin/cargo")
        if os.path.isfile(cargo):
            print("yevc is older than runtime/codegen "
                  "sources; rebuilding with cargo build")
            run([cargo, "build"], cwd=REPO)
        else:
            raise Fail(4, "stale yevc (older than "
                          + ", ".join(os.path.relpath(p, REPO)
                                      for p in stale)
                          + ") and cargo not found; rebuild "
                            "yevc first")
    return yevc


def find_build_tools():
    sdk = (os.environ.get("ANDROID_HOME")
           or os.environ.get("ANDROID_SDK_ROOT")
           or os.path.expanduser("~/Android/sdk"))
    bt_root = os.path.join(sdk, "build-tools")
    candidates = []
    if os.path.isdir(bt_root):
        for name in sorted(os.listdir(bt_root), reverse=True):
            path = os.path.join(bt_root, name)
            if all(os.path.isfile(os.path.join(path, t))
                   for t in ("aapt2", "apksigner")):
                candidates.append(path)
    if not candidates:
        raise Fail(4, f"Android build-tools not found under "
                      f"{bt_root}; set ANDROID_HOME")
    return candidates[0]


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Build an installable Android APK from "
                    "a YEV Studio app (see module docstring)")
    parser.add_argument("source", help="input .yev file")
    parser.add_argument("app_name", help="display app name")
    parser.add_argument("--out-dir", default=os.path.expanduser(
        "~/workspace/yev-studio-apk"))
    parser.add_argument("--slug", default="")
    parser.add_argument("--package", default="")
    parser.add_argument("--version-name", default="1.0.0")
    parser.add_argument("--version-code", type=int, default=1)
    parser.add_argument("--min-sdk", type=int, default=23)
    parser.add_argument("--icon-color", default="")
    parser.add_argument("--accent", default="")
    parser.add_argument("--accent2", default="")
    parser.add_argument("--icon-style", default="")
    parser.add_argument("--keystore", default="")
    parser.add_argument("--icon-png", default="")
    parser.add_argument("--permission", action="append",
                        default=[])
    parser.add_argument("--privacy-note", default="")
    parser.add_argument("--keep-work", action="store_true")
    parser.add_argument("--no-host-test", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    source = os.path.abspath(args.source)
    if not os.path.isfile(source):
        raise Fail(2, f"source file not found: {source}")
    if not source.endswith(".yev"):
        raise Fail(2, f"source must be a .yev file: {source}")
    if not args.app_name.strip():
        raise Fail(2, "app name must not be empty")
    if args.version_code < 1:
        raise Fail(2, "--version-code must be >= 1")
    if not (21 <= args.min_sdk <= 34):
        raise Fail(2, "--min-sdk must be between 21 and 34")
    for flag, value in (("--icon-color", args.icon_color),
                        ("--accent", args.accent),
                        ("--accent2", args.accent2)):
        if value and not re.fullmatch(r"#[0-9A-Fa-f]{6}",
                                      value):
            raise Fail(2, f"{flag} must look like #RRGGBB")
    # Launcher + in-app identity are one: known apps map to
    # their product motif/colours, any other app derives a
    # stable motif/palette from its name, and explicit flags
    # override. No app falls back to a uniform green mark.
    known_identity = [
        (("نبض", "nabdh"), "#7C3AED", "#D946EF", "pulse"),
        (("سوق", "souq"), "#F97316", "#EF4444", "cart"),
        (("طقس", "external-app"), "#FF5E3A", "#DB2777", "sun"),
        (("صرف", "external-app"), "#7C3AED", "#D946EF", "coin"),
        (("مكتب", "maktab"), "#059669", "#EAB308", "book"),
        (("لياق", "صحت", "liyaqa"), "#E11D48", "#F97316",
         "heart"),
        (("وسائط", "external-app", "media"), "#2563EB", "#9333EA",
         "media"),
    ]
    hay = (args.app_name + " " + args.slug + " "
           + os.path.basename(source)).lower()
    derived = None
    for keys, c1, c2, style in known_identity:
        if any(k in hay for k in keys):
            derived = (c1, c2, style)
            break
    if derived is None:
        choices = [
            ("#7C3AED", "#EC4899", "star"),
            ("#16A34A", "#84CC16", "leaf"),
            ("#0284C7", "#6366F1", "wave"),
            ("#0F766E", "#2563EB", "pulse"),
            ("#D97706", "#DC2626", "awning"),
            ("#EA580C", "#DB2777", "sun"),
            ("#0F766E", "#EAB308", "book"),
            ("#1D4ED8", "#9333EA", "media"),
        ]
        h = 2166136261
        for byte in hay.encode("utf-8"):
            h ^= byte
            h = (h * 16777619) & 0xFFFFFFFF
        derived = choices[h % len(choices)]
    if not args.accent:
        args.accent = derived[0]
    if not args.accent2:
        args.accent2 = derived[1]
    if not args.icon_style:
        args.icon_style = derived[2]
    if not args.icon_color:
        args.icon_color = args.accent
    # In-app motif numbers (std/studio_ui.yev); cart/media
    # reuse the closest in-app motifs, launcher keeps its own.
    icon_styles = {"pulse": 0, "awning": 1, "cart": 1,
                   "star": 2, "leaf": 3, "wave": 4,
                   "media": 4, "sun": 5, "coin": 6,
                   "book": 7, "heart": 8}
    if args.icon_style not in icon_styles:
        raise Fail(2, "--icon-style must be one of "
                      + ", ".join(sorted(icon_styles)))
    def hex_int(value):
        return int(value[1:], 16) if value else 0
    identity = (hex_int(args.accent),
                hex_int(args.accent2),
                icon_styles[args.icon_style])
    slug = args.slug or slugify(args.app_name) or slugify(
        os.path.splitext(os.path.basename(source))[0]) or "app"
    if not re.fullmatch(r"[a-z][a-z0-9-]*", slug):
        raise Fail(2, f"invalid slug {slug!r}; use lowercase "
                      f"letters, digits and dashes")
    package = args.package or (
        "com.yev.studio." + slug.replace("-", "_"))
    if not re.fullmatch(
            r"[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+", package):
        raise Fail(2, f"invalid package id {package!r}")
    if args.keystore:
        if not os.path.isfile(args.keystore):
            raise Fail(2, f"keystore not found: {args.keystore}")
        for var in ("YEV_KEYSTORE_PASSWORD", "YEV_KEY_ALIAS"):
            if not os.environ.get(var):
                raise Fail(2, f"--keystore needs {var} in the "
                              f"environment")

    if args.icon_png:
        if not os.path.isfile(args.icon_png):
            raise Fail(2, f"icon PNG not found: "
                          f"{args.icon_png}")
        with open(args.icon_png, "rb") as fh:
            if fh.read(8) != b"\x89PNG\r\n\x1a\n":
                raise Fail(2, "--icon-png must be a PNG "
                              "file")
    permissions = []
    for item in args.permission:
        if "=" not in item:
            raise Fail(2, "--permission must look like "
                          "name=reason")
        pname, reason = item.split("=", 1)
        if not re.fullmatch(r"[a-z][a-z0-9_]*", pname) \
                or not reason.strip():
            raise Fail(2, f"invalid --permission {item!r}")
        permissions.append((pname, reason.strip()))
    yevc = find_yevc()
    build_tools = find_build_tools()
    out_dir = os.path.abspath(args.out_dir)
    os.makedirs(out_dir, exist_ok=True)
    with open(source, encoding="utf-8") as f:
        src = f.read()

    work_root = tempfile.mkdtemp(prefix="yev-studio-apk-")
    project = os.path.join(work_root, slug)
    entry_dir = os.path.join(project, "src")
    os.makedirs(entry_dir)
    try:
        generated, shape = generate_entry(
            src, args.app_name, os.path.dirname(source),
            entry_dir, identity)
        if shape == "studio-ui" and "{" in generated:
            # Computed preview values: run the app itself
            # (same as the Studio preview) and substitute
            # {key} placeholders with its preview:key=value
            # output, so the phone shows the real numbers
            # the developer saw in the preview, never the
            # literal placeholder.
            try:
                out = run([yevc, "run", source], capture=True)
                values = dict(re.findall(
                    r"^preview:([A-Za-z0-9_]+)=(.*)$", out,
                    re.M))
                live_keys = set(live_keys_of(src))
                seeds = []
                for key, value in values.items():
                    if key in live_keys:
                        # Keep the {key} template in the
                        # APK; seed the build-time value so
                        # the first frame matches the
                        # preview until a live fetch lands.
                        seeds.append(
                            "    let _seed_" + key
                            + " = studio_live_seed("
                            + "&mut app, &\"" + key
                            + "\", &\""
                            + yev_escape(value.strip())
                            + "\");")
                    else:
                        generated = generated.replace(
                            "{" + key + "}", value.strip())
                if seeds:
                    generated = generated.replace(
                        "    // __LIVE_SEEDS__",
                        "\n".join(seeds))
                    print("live seed values: "
                          + ", ".join(sorted(live_keys
                                             & set(values))))
                if values:
                    print("computed preview values: "
                          + ", ".join(sorted(values)))
            except Fail:
                print("warning: could not run app for "
                      "computed preview values; unresolved "
                      "placeholders are stripped on device")
        entry = os.path.join(entry_dir, "main.yev")
        with open(entry, "w", encoding="utf-8") as f:
            f.write(generated)
        with open(os.path.join(project, "yev.toml"), "w",
                  encoding="utf-8") as f:
            f.write(
                f"[package]\nname = {toml_escape(slug)}\n"
                f"version = {toml_escape(args.version_name)}\n"
                f'entry = "src/main.yev"\n\n[dependencies]\n\n'
                f"[mobile]\n"
                f"name = {toml_escape(args.app_name)}\n"
                f"id = {toml_escape(package)}\n"
                f"application_id = {toml_escape(package)}\n"
                f"bundle_id = {toml_escape(package)}\n"
                f'platforms = ["android"]\n'
                f"min_android = {args.min_sdk}\n"
                f"target_android = 34\n"
                f'icon_color = {toml_escape(args.icon_color)}\n'
                f'icon_color2 = {toml_escape(args.accent2)}\n'
                f'icon_style = {toml_escape(args.icon_style)}\n'
                + ('icon = "assets/icon.png"\n'
                   if args.icon_png else "")
                + "\n[mobile.permissions]\n"
                + "".join(
                    f"{pname} = {toml_escape(reason)}\n"
                    for pname, reason in permissions)
                + "\n[mobile.privacy]\n"
                + "app_data = "
                + toml_escape(args.privacy_note or
                    "App data stays on this device "
                    "| linked=no | shared=no "
                    "| tracking=no")
                + "\n")
        if args.icon_png:
            assets = os.path.join(project, "assets")
            os.makedirs(assets, exist_ok=True)
            shutil.copyfile(
                os.path.abspath(args.icon_png),
                os.path.join(assets, "icon.png"))
        run([yevc, "check", entry], capture=True)
        if shape == "studio-ui" and not args.no_host_test:
            run([yevc, "run", entry], capture=True)
        # Stable debug keystore across builds (see docstring).
        debug_ks = os.path.join(SCRIPT_DIR, "debug.keystore")
        project_ks = os.path.join(project, "android",
                                  "debug.keystore")
        if not args.keystore and os.path.isfile(debug_ks):
            os.makedirs(os.path.dirname(project_ks),
                        exist_ok=True)
            shutil.copyfile(debug_ks, project_ks)
        cmd = [yevc, "mobile", "build", project,
               "--out", out_dir,
               "--version-code", str(args.version_code),
               "--version-name", args.version_name,
               "--no-aab"]
        if args.keystore:
            cmd += ["--keystore",
                    os.path.abspath(args.keystore)]
        run(cmd, capture=True)
        if not args.keystore and os.path.isfile(project_ks) \
                and not os.path.isfile(debug_ks):
            shutil.copyfile(project_ks, debug_ks)
            print(f"saved stable debug keystore: {debug_ks}")
        apk = os.path.join(out_dir, slug + ".apk")
        if not os.path.isfile(apk):
            raise Fail(5, f"mobile build reported success but "
                          f"{apk} does not exist")
        verify = run([os.path.join(build_tools, "apksigner"),
                      "verify", "--verbose", apk],
                     capture=True)
        badging = run([os.path.join(build_tools, "aapt2"),
                       "dump", "badging", apk], capture=True)
        info = {"apk": apk, "app_name": args.app_name,
                "slug": slug, "package": package,
                "shape": shape,
                "size_bytes": os.path.getsize(apk),
                "sha256": hashlib.sha256(
                    open(apk, "rb").read()).hexdigest(),
                "signed": "release" if args.keystore
                          else "debug"}
        for key, pattern in (
                ("version_code", r"versionCode='([^']+)'"),
                ("version_name", r"versionName='([^']+)'"),
                ("min_sdk", r"sdkVersion:'([^']+)'"),
                ("target_sdk", r"targetSdkVersion:'([^']+)'"),
                ("label", r"application-label:'([^']+)'")):
            m = re.search(pattern, badging)
            if m:
                info[key] = m.group(1)
        m = re.search(r"native-code: (.+)", badging)
        if m:
            info["native_code"] = m.group(1).strip()
        if "Verifies" not in verify:
            raise Fail(5, "apksigner verify did not report "
                          "'Verifies'")
        print(f"APK={apk}")
        print(f"APK_SIZE={info['size_bytes']}")
        print(f"APK_SHA256={info['sha256']}")
        if args.json:
            print("JSON=" + json.dumps(info, ensure_ascii=False))
        return 0
    finally:
        if args.keep_work:
            print(f"work kept in {work_root}")
        else:
            shutil.rmtree(work_root, ignore_errors=True)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Fail as e:
        print(f"error[{e.code}]: {e}", file=sys.stderr)
        sys.exit(e.code)
