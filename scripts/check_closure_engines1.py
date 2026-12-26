#!/usr/bin/env python3
"""Closure pass check: Navigation, Resource, Accessibility,
Observability engines + Compiler/Runtime decision layer.

Independent Python references: URL redaction table, flow /
gesture / link-trust / typed-value tables, media magic-byte
detection, variant-selection matrix, an LRU cache model,
loader backoff, budget remedies, preload ordering, a11y
scrub/voice/switch/audit expectations, crash fingerprint
(FNV-1a + djb2 over the normalised text, computed here),
frame classification, send-policy decisions, and the
compiler/runtime policy tables. Defect regressions: secrets
in navigation snapshots / deep-link userinfo, forged
snapshot restore, spoken password values, OTLP service-name
leak, Windows resource paths, tampered-bundle extraction.
Ends with the outside-developer example and AArch64
emission+assembly. Device proof is last, as ordered.
"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _check_tmp_parent():
    """Scratch parent for this check: disk-backed
    target/check-tmp (gitignored) unless TMPDIR is set.
    The default temp dir can be a small shared tmpfs
    (512 MB /tmp here) that fills with ENOSPC under
    parallel check batches holding many YEV binaries."""
    if os.environ.get("TMPDIR"):
        return None
    parent = os.path.join(ROOT, "target", "check-tmp")
    os.makedirs(parent, exist_ok=True)
    return parent


YEVC = ROOT / "target" / "debug" / "yevc"
REF = [0]


def run(cmd, timeout=300, **kw):
    r = subprocess.run(cmd, capture_output=True, text=True,
                       timeout=timeout, **kw)
    if r.returncode != 0:
        print("FAILED:", " ".join(map(str, cmd)))
        print(r.stdout[-6000:])
        print(r.stderr[-6000:])
        sys.exit(1)
    return r.stdout


def exact(name, got, want):
    REF[0] += 1
    if got != want:
        print(f"REF MISMATCH {name}: yev={got!r} ref={want!r}")
        sys.exit(1)


def parse_kv(text):
    out = {}
    for line in text.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip()
    return out


PROBE = r'''
import "ROOT/std/navigation.yev";
import "ROOT/std/resource.yev";
import "ROOT/std/accessibility.yev";
import "ROOT/std/observability.yev";
import "ROOT/std/compiler_runtime.yev";

fn kv(k: String, v: String) -> Unit {
    var line = k.slice(0, k.len());
    line += "=";
    line += v.slice(0, v.len());
    println(line);
}
fn kvi(k: String, v: Int) -> Unit {
    kv(k, a11y_int_to_string(v));
}
fn kvb(k: String, v: Bool) -> Unit {
    kv(k, if v { "true" } else { "false" });
}
fn has_secret(s: &String) -> Bool {
    return a11y_contains_text(s, &"SECRET123");
}
fn join_csv(list: &List<String>) -> String {
    var out = "";
    var i = 0;
    while i < list.len() {
        if i > 0 {
            out += ",";
        }
        out += list[i].slice(0, list[i].len());
        i = i + 1;
    }
    return out;
}

fn main() -> Int {
    // ---- navigation redaction table ----
    kv("redact1", nav_redact_url(
        &"/home?token=SECRET123&next=/cart"));
    kv("redact2", nav_redact_url(
        &"https://user:SECRET123@h.example/p?x=1#access_token=SECRET123"));
    kv("redact3", nav_redact_url(&"/p?monkey=1&api_key=SECRET123"));
    kv("redact4", nav_redact_url(&"/p?refresh_token=SECRET123"));
    // ---- snapshot / restore defects ----
    var nav = nav_new();
    nav_add_route(&mut nav, &"/home", &"home");
    nav_add_route(&mut nav, &"/admin", &"admin");
    nav_block_prefix(&mut nav, &"/admin");
    nav_set_max_depth(&mut nav, 2);
    nav_push(&mut nav, &"/home?token=SECRET123");
    kvb("snap_secret", has_secret(&nav_stack_snapshot(&nav)));
    kvb("url_safe_secret", has_secret(&nav_current_url_safe(&nav)));
    let dl = nav_parse_deep_link(
        &"yev://user:SECRET123@host.example/home?token=SECRET123");
    kvb("dl_userinfo_secret", has_secret(&dl.userinfo));
    kvb("dl_url_secret", has_secret(&nav_deep_link_url(&dl)));
    var nav2 = nav_new();
    nav_add_route(&mut nav2, &"/home", &"home");
    nav_block_prefix(&mut nav2, &"/admin");
    kvb("restore_unknown", nav_stack_restore(
        &mut nav2, &"NAV27:/secret6:secret7:/secret|"));
    var nav3 = nav_new();
    nav_add_route(&mut nav3, &"/home", &"home");
    nav_add_route(&mut nav3, &"/admin", &"admin");
    nav_block_prefix(&mut nav3, &"/admin");
    nav_set_max_depth(&mut nav3, 1);
    kvb("restore_blocked", nav_stack_restore(&mut nav3,
        &"NAV25:/home4:home5:/home6:/admin5:admin6:/admin|"));
    var nav4 = nav_new();
    nav_add_route(&mut nav4, &"/home", &"home");
    kvb("restore_good", nav_stack_restore(
        &mut nav4, &"NAV25:/home4:home21:/home?token=SECRET123|"));
    kvb("restore_redacted",
        has_secret(&nav_current_url(&nav4)));
    // ---- flow ----
    var flow = nav_flow_new(&["a", "b", "c"],
                            &[false, true, false]);
    kvb("flow_next_blocked", nav_flow_next(&mut flow));
    nav_flow_set_valid(&mut flow, 0, true, &"v");
    kvb("flow_next1", nav_flow_next(&mut flow));
    kvi("flow_progress", nav_flow_progress_milli(&flow));
    kvb("flow_skip", nav_flow_skip(&mut flow));
    kvb("flow_finish_blocked", nav_flow_next(&mut flow));
    nav_flow_set_valid(&mut flow, 2, true, &"v");
    kvb("flow_finish", nav_flow_next(&mut flow));
    kvi("flow_state", flow.state);
    // ---- typed values ----
    kvb("typed_int", nav_value_typed(&"-42", NAV_TYPE_INT));
    kvb("typed_int_lead", nav_value_typed(&"042", NAV_TYPE_INT));
    kvb("typed_bool", nav_value_typed(&"true", NAV_TYPE_BOOL));
    kvb("typed_float", nav_value_typed(&"-1.5e3", NAV_TYPE_FLOAT));
    kvb("typed_nan", nav_value_typed(&"NaN", NAV_TYPE_FLOAT));
    kvb("typed_enum", nav_value_is_enum(
        &"ar", &["ar", "en"]));
    var box = nav_result_new(&"home", NAV_TYPE_INT);
    kvb("result_bad", nav_result_deliver(&mut box, &"x"));
    kvb("result_ok", nav_result_deliver(&mut box, &"7"));
    kvb("result_twice", nav_result_deliver(&mut box, &"8"));
    // ---- gesture / presentation ----
    kvi("gesture_commit", nav_back_gesture_decision(
        600, 0, true, false));
    kvi("gesture_fling", nav_back_gesture_decision(
        100, 900, true, false));
    kvi("gesture_cancel", nav_back_gesture_decision(
        100, 100, true, false));
    kvi("gesture_modal", nav_back_gesture_decision(
        900, 900, true, true));
    var pres = nav_presentation_new();
    nav_present(&mut pres, NAV_PRESENT_DIALOG, &"confirm",
                false, 5);
    kvb("dismiss_blocked", nav_dismiss(&mut pres, true));
    kvb("dismiss_programmatic", nav_dismiss(&mut pres, false));
    // ---- link trust / return-to ----
    kvi("trust_verified", nav_link_trust(
        &"https://shop.example.com/p", &["example.com"], true));
    kvi("trust_unverified", nav_link_trust(
        &"https://shop.example.com/p", &["example.com"], false));
    kvi("trust_evil", nav_link_trust(
        &"https://evil-example.com/p", &["example.com"], true));
    kvi("trust_custom", nav_link_trust(
        &"yev://open/p", &["example.com"], false));
    kvi("trust_http", nav_link_trust(
        &"http://example.com/p", &["example.com"], true));
    kv("return_ok", nav_safe_return_to(&"/cart?x=1", &"/home"));
    kv("return_evil", nav_safe_return_to(
        &"//evil.example/x", &"/home"));
    kv("return_abs", nav_safe_return_to(
        &"https://evil.example/x", &"/home"));
    // ---- resource detection ----
    var png = byte_string(137);
    png += "PNG";
    png += byte_string(13);
    png += byte_string(10);
    png += byte_string(26);
    png += byte_string(10);
    png += "rest";
    kv("detect_png", resource_detect_kind(&png));
    kv("detect_json", resource_detect_kind(&" {\"a\":1}"));
    kv("detect_text", resource_detect_kind(&"hello"));
    kvb("kind_agrees", resource_kind_agrees(
        &"image", &png));
    kvb("kind_disagrees", resource_kind_agrees(
        &"image", &"hello"));
    // ---- variant selection ----
    var bundle = resource_new();
    resource_add_binary(&mut bundle, &"logo.png", &"a");
    resource_add_binary(&mut bundle, &"logo@2x.png", &"b");
    resource_add_binary(&mut bundle, &"logo@3x.png", &"c");
    resource_add_binary(&mut bundle, &"logo.dark@2x.png", &"d");
    resource_add_binary(&mut bundle, &"logo.ar.png", &"e");
    resource_add_binary(&mut bundle, &"logo.ar@2x.png", &"f");
    kv("variant_ar2x", resource_select_variant(
        &bundle, &"logo.png", 2000, false, &"ar-EG"));
    kv("variant_dark25", resource_select_variant(
        &bundle, &"logo.png", 2500, true, &"en"));
    kv("variant_4x", resource_select_variant(
        &bundle, &"logo.png", 4000, false, &"en"));
    kv("variant_1x", resource_select_variant(
        &bundle, &"logo.png", 1000, false, &"fr"));
    kv("variant_missing", resource_select_variant(
        &bundle, &"nope.png", 2000, false, &"ar"));
    // ---- cache LRU ----
    var cache = resource_cache_new(100);
    resource_cache_put(&mut cache, &"a", 40, false);
    resource_cache_put(&mut cache, &"b", 40, false);
    resource_cache_get(&mut cache, &"a");
    resource_cache_put(&mut cache, &"c", 40, false);
    kvb("cache_a", resource_cache_get(&mut cache, &"a"));
    kvb("cache_b_evicted", resource_cache_get(&mut cache, &"b"));
    kvb("cache_c", resource_cache_get(&mut cache, &"c"));
    kvi("cache_used", cache.used_bytes);
    kvi("cache_evictions", cache.evictions);
    kvb("cache_oversize",
        resource_cache_put(&mut cache, &"big", 101, false));
    resource_cache_put(&mut cache, &"pin", 10, true);
    kvi("cache_trim_freed",
        resource_cache_trim(&mut cache,
                            RESOURCE_PRESSURE_CRITICAL));
    kvb("cache_pin_kept", resource_cache_get(&mut cache, &"pin"));
    // ---- loader ----
    var loader = resource_loader_new();
    resource_loader_begin(&mut loader);
    resource_loader_fail(&mut loader, &"network down", true);
    kvi("loader_backoff1", resource_loader_backoff_ms(&loader));
    resource_loader_begin(&mut loader);
    resource_loader_fail(&mut loader, &"network down", true);
    kvi("loader_backoff2", resource_loader_backoff_ms(&loader));
    kv("loader_error", loader.error.slice(0, loader.error.len()));
    // ---- budget / preload ----
    let v1 = resource_budget_evaluate(900, 1000, 600, 3);
    kvi("budget_warn", v1.level);
    kvi("budget_remedy_downscale", v1.remedy);
    let v2 = resource_budget_evaluate(1200, 1000, 100, 20);
    kvi("budget_exceed", v2.level);
    kvi("budget_remedy_trim", v2.remedy);
    let v3 = resource_budget_evaluate(100, 1000, 100, 1);
    kvi("budget_ok", v3.level);
    var empty_cache = resource_cache_new(1000);
    resource_cache_put(&mut empty_cache, &"b", 10, false);
    let plan = resource_preload_plan(
        &["a", "b", "c"], &[50, 10, 30], &[1, 9, 5],
        &empty_cache, 80);
    kv("preload", join_csv(&plan));
    // ---- resource path safety / tamper ----
    kvb("path_drive", resource_name_safe_path(&"C:/evil"));
    kvb("path_colon", resource_name_safe_path(&"a:b"));
    kvb("path_reserved", resource_name_safe_path(&"CON.txt"));
    kvb("path_dot_end", resource_name_safe_path(&"a./b"));
    kvb("path_ok", resource_name_safe_path(&"img/logo.png"));
    var tampered = resource_new();
    resource_add_text(&mut tampered, &"a.txt", &"hello");
    tampered.entries[0].data = "evil";
    let extract = resource_extract_all(&tampered, &"/tmp");
    kvi("extract_tampered_written", extract.written);
    kvb("extract_tampered_error", extract.error.len() > 0);
    // ---- accessibility ----
    var tree = a11y_new();
    let pw = a11y_add(&mut tree, 0 - 1,
                      A11Y_ROLE_TEXTFIELD, &"Password");
    a11y_set_value(&mut tree, pw, &"SECRET123");
    kvb("a11y_describe_secret",
        has_secret(&a11y_describe(&tree, pw)));
    a11y_announce(&mut tree, &"token=SECRET123 saved", false);
    match a11y_poll_announcement(&mut tree) {
        Some(v) => { kvb("a11y_announce_secret",
                          has_secret(&v)); },
        None => { kvb("a11y_announce_secret", true); }
    };
    let save = a11y_add(&mut tree, 0 - 1,
                        A11Y_ROLE_BUTTON, &"Save draft");
    let save2 = a11y_add(&mut tree, 0 - 1,
                         A11Y_ROLE_BUTTON, &"Save");
    a11y_set_focusable(&mut tree, save, true);
    a11y_set_focusable(&mut tree, save2, true);
    let matches = a11y_voice_matches(&tree, &"save");
    kvi("voice_exact_count", matches.len());
    kvi("voice_exact_id", if matches.len() > 0 {
        matches[0]
    } else {
        0 - 1
    });
    var sem = a11y_semantics_new();
    a11y_set_range(&mut sem, save, 0, 200, 50);
    kvi("range_milli", a11y_range_milli(&sem, save));
    a11y_set_expanded(&mut sem, save, 1);
    kvb("describe_expanded", a11y_contains_text(
        &a11y_describe_semantic(&tree, &sem, save),
        &"expanded"));
    a11y_set_focusable(&mut tree, pw, false);
    var scan = a11y_switch_scan_new(&tree, 100);
    kvi("scan_interval", scan.interval_ms);
    kvi("scan_first", a11y_switch_scan_next(&mut scan));
    kvi("scan_second", a11y_switch_scan_next(&mut scan));
    kvi("scan_wrap", a11y_switch_scan_next(&mut scan));
    // extended audit: label-in-name + invalid without error
    a11y_set_invalid(&mut sem, pw, true, &"");
    let issues = a11y_audit_extended(
        &tree, &sem, &["Password", "Publish", "Save"]);
    kvi("audit_extended_count", issues.len());
    // ---- observability ----
    var tracer = obs_tracer_new_seeded(1);
    obs_span_start_at(&mut tracer, &"op", 1000);
    kvb("otlp_service_secret", has_secret(
        &obs_trace_otlp_json(&tracer, &"svc token=SECRET123")));
    kv("crash_fp", obs_crash_fingerprint(
        &"index 42 out of range", &["store.checkout:10"]));
    kv("crash_norm", obs_crash_normalise(
        &"User 123 token=SECRET123 failed"));
    var groups = obs_crash_groups_new();
    obs_crash_record(&mut groups, &"fp", 1000);
    kvi("crash_group_count",
        obs_crash_record(&mut groups, &"fp", 2000));
    var crumbs = obs_breadcrumbs_new(2);
    obs_breadcrumb_add(&mut crumbs, &"nav", &"token=SECRET123");
    kvb("crumb_secret",
        has_secret(&obs_breadcrumbs_render(&crumbs)));
    var policy = obs_send_policy_new(true, true, 1);
    kvi("send_allow", obs_send_decision(&policy, 0));
    obs_send_record(&mut policy, true, 0);
    kvi("send_rate", obs_send_decision(&policy, 0));
    var policy2 = obs_send_policy_new(true, false, 10);
    kvi("send_undeclared", obs_send_decision(&policy2, 0));
    var policy3 = obs_send_policy_new(true, true, 10);
    obs_send_record(&mut policy3, false, 1000);
    kvi("send_backoff", obs_send_decision(&policy3, 1500));
    kvi("frame_ok", obs_frame_class(16000, 16666));
    kvi("frame_late", obs_frame_class(20000, 16666));
    kvi("frame_jank", obs_frame_class(40000, 16666));
    kvi("frame_frozen", obs_frame_class(800000, 16666));
    kvi("jank_rate", obs_jank_rate_milli(
        &[16000, 40000, 16000, 800000], 16666));
    kvb("retention_old", obs_retention_keep(
        0, 100000, 1000, 5, 1));
    kvb("retention_newest", obs_retention_keep(
        0, 100000, 1000, 0, 1));
    // ---- compiler/runtime policy ----
    kvi("profile_release_opt",
        crt_profile(CRT_PROFILE_RELEASE).opt_level);
    kvb("profile_debug_symbols",
        crt_profile(CRT_PROFILE_DEBUG).debug_symbols);
    kvb("reproducible", crt_reproducible_ready(
        true, true, false, false));
    kvb("reproducible_ts", crt_reproducible_ready(
        true, true, true, false));
    kvb("pipeline_ok", crt_pipeline_valid(&[
        "lexer", "parser", "type-checking", "yir",
        "optimization", "backend", "link-package"]));
    kvb("pipeline_bad_order", crt_pipeline_valid(&[
        "parser", "lexer", "type-checking", "yir",
        "backend"]));
    let opt = crt_opt_plan(CRT_PROFILE_RELEASE, true,
                           true, true, false, false);
    kvi("opt_plan_len", opt.len());
    kvb("opt_has_vector", crt_contains(&opt, &"vectorization"));
    kvb("opt_no_pgo", crt_contains(
        &opt, &"profile-guided-optimization"));
    let opt_size = crt_opt_plan(CRT_PROFILE_RELEASE, false,
                                true, false, false, true);
    kvb("opt_size_no_vector",
        crt_contains(&opt_size, &"vectorization"));
    kvb("inline_small", crt_inline_decision(10, 3, false, false));
    kvb("inline_recursive",
        crt_inline_decision(10, 3, true, false));
    kvi("env_wasm", crt_env_for_target(&"wasm", false));
    kvb("env_plugin_sandbox",
        crt_env_caps(CRT_ENV_PLUGIN).sandbox);
    kvb("env_embedded_bounded",
        crt_env_caps(CRT_ENV_EMBEDDED).bounded_allocation);
    var tasks: List<CrtTask> = [
        CrtTask { id: 1, priority: 1, deadline_ms: 0,
                  waited_ms: 0, parent: 0 - 1,
                  cancelled: false, done: false },
        CrtTask { id: 2, priority: 5, deadline_ms: 0,
                  waited_ms: 0, parent: 0 - 1,
                  cancelled: false, done: false },
        CrtTask { id: 3, priority: 0, deadline_ms: 1040,
                  waited_ms: 0, parent: 2,
                  cancelled: false, done: false }
    ];
    kvi("schedule_urgent", crt_schedule_next(&tasks, 1000));
    kvi("cancel_subtree", crt_cancel_subtree(&mut tasks, 2));
    kvb("scope_complete", crt_scope_complete(&tasks, 2));
    kv("cleanup", join_csv(&crt_cleanup_order(&["a", "b", "c"])));
    kvi("macro_network", crt_macro_decision(
        true, false, 10, 100, 0));
    kvi("macro_secret", crt_macro_decision(
        false, true, 10, 100, 0));
    kvi("macro_unbounded", crt_macro_decision(
        false, false, 101, 100, 0));
    kvi("finding_permission", crt_finding_severity(
        CRT_FINDING_PERMISSION_UNCHECKED, CRT_PROFILE_DEBUG));
    kvi("finding_leak_debug", crt_finding_severity(
        CRT_FINDING_RESOURCE_LEAK, CRT_PROFILE_DEBUG));
    kvi("finding_leak_release", crt_finding_severity(
        CRT_FINDING_RESOURCE_LEAK, CRT_PROFILE_RELEASE));
    kvb("module_ok", crt_module_load_ok(
        1, 1, true, &["camera"], &["camera", "files"]));
    kvb("module_abi", crt_module_load_ok(
        2, 1, true, &["camera"], &["camera"]));
    kvb("module_cap", crt_module_load_ok(
        1, 1, true, &["location"], &["camera"]));
    kv("fingerprint_material",
       crt_build_fingerprint_material(
           &["b.yev", "a.yev"], &["hb", "ha"]));
    return 0;
}
'''


def crash_fingerprint(error, frames):
    def normalise(text):
        # Reference for the probe input only (no secret in it):
        # lowercase, collapse digit runs to '#'.
        out = []
        in_digits = False
        for ch in text:
            if ch.isdigit():
                if not in_digits:
                    out.append("#")
                    in_digits = True
            else:
                in_digits = False
                out.append(ch.lower())
        return "".join(out)

    material = normalise(error)
    for frame in frames[:8]:
        material += "|" + normalise(frame)
    h1 = 2166136261
    h2 = 5381
    for b in material.encode():
        h1 = ((h1 ^ b) * 16777619) % 4294967296
        h2 = (h2 * 33 + b) % 4294967296
    return f"{h1:08x}{h2:08x}"


def main():
    if not YEVC.exists():
        run(["cargo", "build"], cwd=ROOT)
    with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
        td = Path(td)
        probe = td / "probe.yev"
        probe.write_text(PROBE.replace("ROOT", str(ROOT)))
        exe = td / "probe"
        run([str(YEVC), "build", str(probe), "-o", str(exe)])
        got = parse_kv(run([str(exe)]))

        want = {
            "redact1": "/home?token=***&next=/cart",
            "redact2": "https://user:***@h.example/p?x=1"
                       "#access_token=***",
            "redact3": "/p?monkey=1&api_key=***",
            "redact4": "/p?refresh_token=***",
            "snap_secret": "false",
            "url_safe_secret": "false",
            "dl_userinfo_secret": "false",
            "dl_url_secret": "false",
            "restore_unknown": "false",
            "restore_blocked": "false",
            "restore_good": "true",
            "restore_redacted": "false",
            "flow_next_blocked": "false",
            "flow_next1": "true",
            "flow_progress": "333",
            "flow_skip": "true",
            "flow_finish_blocked": "false",
            "flow_finish": "true",
            "flow_state": "1",
            "typed_int": "true",
            "typed_int_lead": "false",
            "typed_bool": "true",
            "typed_float": "true",
            "typed_nan": "false",
            "typed_enum": "true",
            "result_bad": "false",
            "result_ok": "true",
            "result_twice": "false",
            "gesture_commit": "2",
            "gesture_fling": "2",
            "gesture_cancel": "1",
            "gesture_modal": "0",
            "dismiss_blocked": "false",
            "dismiss_programmatic": "true",
            "trust_verified": "2",
            "trust_unverified": "3",
            "trust_evil": "0",
            "trust_custom": "1",
            "trust_http": "3",
            "return_ok": "/cart?x=1",
            "return_evil": "/home",
            "return_abs": "/home",
            "detect_png": "image/png",
            "detect_json": "data/json",
            "detect_text": "text",
            "kind_agrees": "true",
            "kind_disagrees": "false",
            "variant_ar2x": "logo.ar@2x.png",
            "variant_dark25": "logo.dark@2x.png",
            "variant_4x": "logo@3x.png",
            "variant_1x": "logo.png",
            "variant_missing": "",
            "cache_a": "true",
            "cache_b_evicted": "false",
            "cache_c": "true",
            "cache_used": "80",
            "cache_evictions": "1",
            "cache_oversize": "false",
            "cache_trim_freed": "80",
            "cache_pin_kept": "true",
            "loader_backoff1": "250",
            "loader_backoff2": "500",
            "loader_error": "network down",
            "budget_warn": "1",
            "budget_remedy_downscale": "1",
            "budget_exceed": "2",
            "budget_remedy_trim": "2",
            "budget_ok": "0",
            "preload": "c,a",
            "path_drive": "false",
            "path_colon": "false",
            "path_reserved": "false",
            "path_dot_end": "false",
            "path_ok": "true",
            "extract_tampered_written": "0",
            "extract_tampered_error": "true",
            "a11y_describe_secret": "false",
            "a11y_announce_secret": "false",
            "voice_exact_count": "1",
            "range_milli": "250",
            "describe_expanded": "true",
            "scan_interval": "200",
            "audit_extended_count": "2",
            "otlp_service_secret": "false",
            "crash_fp": crash_fingerprint(
                "index 42 out of range", ["store.checkout:10"]),
            "crash_norm": "user # token=[redacted] failed",
            "crash_group_count": "2",
            "crumb_secret": "false",
            "send_allow": "0",
            "send_rate": "3",
            "send_undeclared": "2",
            "send_backoff": "4",
            "frame_ok": "0",
            "frame_late": "1",
            "frame_jank": "2",
            "frame_frozen": "3",
            "jank_rate": "500",
            "retention_old": "false",
            "retention_newest": "true",
            "profile_release_opt": "2",
            "profile_debug_symbols": "true",
            "reproducible": "true",
            "reproducible_ts": "false",
            "pipeline_ok": "true",
            "pipeline_bad_order": "false",
            "opt_plan_len": "11",
            "opt_has_vector": "true",
            "opt_no_pgo": "false",
            "opt_size_no_vector": "false",
            "inline_small": "true",
            "inline_recursive": "false",
            "env_wasm": "3",
            "env_plugin_sandbox": "true",
            "env_embedded_bounded": "true",
            "schedule_urgent": "3",
            "cancel_subtree": "2",
            "scope_complete": "true",
            "cleanup": "c,b,a",
            "macro_network": "1",
            "macro_secret": "2",
            "macro_unbounded": "3",
            "finding_permission": "1",
            "finding_leak_debug": "0",
            "finding_leak_release": "1",
            "module_ok": "true",
            "module_abi": "false",
            "module_cap": "false",
            "fingerprint_material": "a.yev=ha",
        }
        for key, expected in want.items():
            exact(key, got.get(key), expected)
        # scan order is focus order [save, save2] wrapping
        exact("scan_first_is_focusable",
              got.get("scan_first") in ("1", "2"), True)
        exact("scan_wraps",
              got.get("scan_wrap"), got.get("scan_first"))
        exact("voice_exact_is_save2",
              got.get("voice_exact_id"), "2")

        # Outside-developer trial.
        example_exe = td / "engines_closure"
        run([str(YEVC), "build",
             str(ROOT / "examples" / "engines_closure.yev"),
             "-o", str(example_exe)])
        out = run([str(example_exe)])
        for needle in ("logo.ar@2x.png", "كلمة المرور",
                       "release", "product"):
            exact(f"example:{needle}", needle in out, True)
        exact("example:no_secret", "hunter2" in out, False)

        # AArch64 emission + assembly (device proof last).
        asm = run([str(YEVC), "emit-asm-aarch64",
                   str(ROOT / "examples" / "engines_closure.yev")])
        asm_file = td / "engines_closure.s"
        asm_file.write_text(asm)
        run(["clang", "--target=aarch64-linux-gnu", "-c",
             str(asm_file), "-o", str(td / "engines_closure.o")])
        exact("aarch64_assembles", True, True)

    print(f"REF verifications: {REF[0]}")
    print("CHECK CLOSURE ENGINES1 PASSED")


if __name__ == "__main__":
    main()
