#!/usr/bin/env python3
"""Deepen wave 11 engines check: secure_storage + files_share
(+ haptics AHAP, the wave-10 remainder).

Full-document standard: every requirement of both spec
documents for these engines that is closable in this
environment is exercised here; the externally blocked rest
(real Android/iOS adapters, device tests) is enumerated in
docs/deepen11-engines.md, not claimed.

Runs a YEV program (assertions + outside-developer trial) and
verifies reference values independently in Python: snapshot
checksum (hashlib), AHAP structure (json), policy decision
table, quota/stream per-mille arithmetic, MIME/UTI mapping,
link parsing, chunk math.
"""
import hashlib
import json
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

YEV_PROGRAM = r'''
import "std/secure_storage.yev";
import "std/files_share.yev";
import "std/haptics.yev";

struct Counter { passed: Int }
fn check(c: &mut Counter, cond: Bool, name: &String) -> Unit {
    if cond {
        c.passed = c.passed + 1;
    } else {
        println("FAIL: " + name);
    }
}
fn check_int(c: &mut Counter, got: Int, want: Int,
             name: &String) -> Unit {
    if got == want {
        c.passed = c.passed + 1;
    } else {
        println("FAIL: " + name + " got=" + to_string(got)
            + " want=" + to_string(want));
    }
}

fn ready_device() -> SecDeviceState {
    var device = sec_device_new(SEC_PLATFORM_ANDROID);
    device.keystore_available = true;
    device.device_unlocked = true;
    device.first_unlock_done = true;
    device.passcode_set = true;
    device.biometric_enrolled = true;
    device.biometric_strength = 2;
    device.hardware_backed_available = true;
    device.enrollment_version = 3;
    return device;
}

fn secure_checks(c: &mut Counter) -> Unit {
    var vault = sec_vault_new(&"0123456789abcdef-salt");
    check(c, sec_vault_salt_ok(&vault), &"salt ok");
    check(c, !sec_vault_salt_ok(&sec_vault_new(&"x")),
          &"short salt flagged");

    // DEFECTS: camelCase/fused sensitive keys reached settings
    check(c, sec_key_looks_sensitive(&"authToken"), &"camel token");
    check(c, sec_key_looks_sensitive(&"privateKey"), &"camel key");
    check(c, sec_key_looks_sensitive(&"APIKey"), &"acronym key");
    check(c, sec_key_looks_sensitive(&"apikey"), &"fused apikey");
    check(c, sec_key_looks_sensitive(&"token2"), &"token digit");
    check(c, !sec_key_looks_sensitive(&"tokenizer"), &"tokenizer ok");
    check(c, !sec_key_looks_sensitive(&"monkey"), &"monkey ok");
    check(c, !sec_key_looks_sensitive(&"keyboard_layout"),
          &"keyboard ok");
    check_int(c, sec_settings_put(&mut vault, &"authToken",
              &"abc"), SEC_ERR_USE_SECRETS, &"camel refused plain");
    // DEFECTS: path-shaped file names
    check(c, !sec_key_valid(&"/etc/passwd"), &"absolute name bad");
    check(c, !sec_key_valid(&"a//b"), &"empty segment bad");
    check(c, !sec_key_valid(&"a/./b"), &"dot segment bad");
    check(c, !sec_key_valid(&"a\\b"), &"backslash bad");
    check(c, sec_key_valid(&"notes/today.txt"), &"nested name ok");

    // settings + typed accessors: missing vs malformed distinct
    check_int(c, sec_settings_put(&mut vault, &"theme", &"dark"),
              SEC_OK, &"setting put");
    check_int(c, sec_settings_put_int(&mut vault, &"volume", 7),
              SEC_OK, &"setting put int");
    check_int(c, sec_settings_get_int(&vault, &"volume").value, 7,
              &"setting get int");
    check_int(c, sec_settings_get_int(&vault, &"missing").error,
              SEC_ERR_NOT_FOUND, &"setting int missing");
    sec_settings_put(&mut vault, &"broken", &"12x");
    check_int(c, sec_settings_get_int(&vault, &"broken").error,
              SEC_ERR_BAD_INPUT, &"setting int malformed");
    sec_settings_put_bool(&mut vault, &"wifi", true);
    check(c, sec_settings_get_bool(&vault, &"wifi").value,
          &"setting bool");
    check_int(c, sec_settings_get_bool(&vault, &"theme").error,
              SEC_ERR_BAD_INPUT, &"setting bool malformed");
    check_int(c, sec_recommended_compartment(&"api_token",
              SEC_COMPARTMENT_SETTINGS), SEC_COMPARTMENT_SECRETS,
              &"recommended compartment secrets");
    check_int(c, sec_recommended_compartment(&"theme", 99),
              SEC_COMPARTMENT_SETTINGS, &"recommended fallback");

    // lock behaviour: failed re-auth locks; regressed clock locks
    check_int(c, sec_unlock(&mut vault, true, 1000), SEC_OK,
              &"unlock");
    check_int(c, sec_secret_put(&mut vault, &"api_token",
              &"s3cret", 1000, 0), SEC_OK, &"secret put");
    check_int(c, sec_secret_version(&vault, &"api_token"), 1,
              &"version while unlocked");
    check_int(c, sec_unlock(&mut vault, false, 1010),
              SEC_ERR_LOCKED, &"failed reauth verdict");
    check(c, !sec_is_unlocked(&vault, 1010),
          &"failed reauth locks vault");
    check_int(c, sec_secret_version(&vault, &"api_token"), 0 - 1,
              &"version gated while locked");
    // rotate must not leak existence while locked
    check_int(c, sec_secret_rotate(&mut vault, &"api_token",
              &"new", 1020, 0), SEC_ERR_LOCKED,
              &"rotate locked existing");
    check_int(c, sec_secret_rotate(&mut vault, &"nope",
              &"new", 1020, 0), SEC_ERR_LOCKED,
              &"rotate locked missing same answer");
    sec_unlock(&mut vault, true, 2000);
    check(c, !sec_is_unlocked(&vault, 1500),
          &"regressed clock not unlocked");
    check_int(c, sec_secret_get(&mut vault, &"api_token",
              1500).error, SEC_ERR_LOCKED, &"regressed get locked");
    check(c, !vault.unlocked, &"regressed clock locks");
    sec_unlock(&mut vault, true, 2000);
    check_int(c, sec_unlock_remaining(&vault, 2100), 200,
              &"unlock remaining");
    // metadata + rotation need + integrity
    let meta = sec_secret_metadata(&mut vault, &"api_token", 2100);
    check(c, meta.ok && meta.version == 1 && !meta.expired,
          &"metadata ok");
    check(c, sec_secret_needs_rotation(&mut vault, &"api_token",
          2100, 50, 0), &"rotation by age");
    check(c, !sec_secret_needs_rotation(&mut vault, &"api_token",
          2100, 5000, 0), &"no rotation young");
    check_int(c, sec_verify_integrity(&mut vault, 2100), 0,
              &"integrity clean");
    sec_simulate_corruption(&mut vault, &"api_token");
    check_int(c, sec_verify_integrity(&mut vault, 2100), 1,
              &"integrity counts corrupt");
    check_int(c, sec_secret_get(&mut vault, &"api_token",
              2100).error, SEC_ERR_INTEGRITY,
              &"corrupt secret refused");
    sec_secret_rotate(&mut vault, &"api_token", &"fresh", 2200, 0);
    check_int(c, sec_verify_integrity(&mut vault, 2200), 0,
              &"integrity after rotate");
    // tag binding: ambiguous field split must not collide
    var v2 = sec_vault_new(&"0123456789abcdef-salt");
    sec_unlock(&mut v2, true, 100);
    sec_secret_put(&mut v2, &"a:b", &"c", 100, 0);
    sec_secret_put(&mut v2, &"a", &"b:c", 100, 0);
    check(c, sec_secret_get(&mut v2, &"a:b", 100).value == "c",
          &"tag split first");
    check(c, sec_secret_get(&mut v2, &"a", 100).value == "b:c",
          &"tag split second");
    println("REF tag_a=" + v2.secrets[0].tag);
    println("REF tag_b=" + v2.secrets[1].tag);

    // files: info/rename/conflict, total cap accounting
    sec_files_put(&mut vault, &"notes.txt", &"hello", 3000);
    check_int(c, sec_files_info(&vault, &"notes.txt").size, 5,
              &"file info size");
    check(c, !sec_files_info(&vault, &"ghost").found,
          &"file info missing");
    check_int(c, sec_files_rename(&mut vault, &"notes.txt",
              &"diary.txt", 3001), SEC_OK, &"file rename");
    sec_files_put(&mut vault, &"other.txt", &"x", 3002);
    check_int(c, sec_files_rename(&mut vault, &"diary.txt",
              &"other.txt", 3003), SEC_ERR_BAD_INPUT,
              &"rename conflict refused");
    check_int(c, sec_secrets_total_bytes(&vault), 5,
              &"secrets total bytes");

    // snapshot: sensitive-named file excluded, checksum honest
    sec_files_put(&mut vault, &"credentials.json", &"{}", 3004);
    check_int(c, sec_snapshot_excluded_count(&vault), 1,
              &"snapshot excluded count");
    let snapshot = sec_snapshot_export(&vault);
    println("REF snapshot_begin");
    println(snapshot.slice(0, snapshot.len() - 1));
    println("REF snapshot_end");
    var restored = sec_vault_new(&"0123456789abcdef-salt");
    check_int(c, sec_snapshot_import(&mut restored, &snapshot,
              4000), SEC_OK, &"snapshot import");
    check_int(c, restored.files.len(), 2,
          &"snapshot files without credentials");
    // crafted snapshot: duplicate key + sensitive key refused
    var dup_body = "YEVSEC1\nS dGhlbWU= ZGFyaw==\n"
        + "S dGhlbWU= bGlnaHQ=\n";
    let dup_snapshot = dup_body + "END "
        + sha256_hex(&dup_body) + "\n";
    check_int(c, sec_snapshot_import(&mut restored,
              &dup_snapshot, 4000), SEC_ERR_TAMPERED_SNAPSHOT,
              &"snapshot duplicate refused");
    var evil_body = "YEVSEC1\nS YXBpX3Rva2Vu c2VjcmV0\n";
    let evil_snapshot = evil_body + "END "
        + sha256_hex(&evil_body) + "\n";
    check_int(c, sec_snapshot_import(&mut restored,
              &evil_snapshot, 4000), SEC_ERR_TAMPERED_SNAPSHOT,
              &"snapshot sensitive refused");

    // redaction
    check(c, sec_redacted_value(SEC_COMPARTMENT_SECRETS,
          &"anything", &"hunter2") == "[redacted]",
          &"redact secret compartment");
    check(c, sec_redacted_value(SEC_COMPARTMENT_SETTINGS,
          &"theme", &"dark") == "dark", &"redact plain passes");
    let line = sec_redact_log_line(
        &"login user=ibrahim api_token=abc123 theme=dark");
    println("REF redacted=" + line);
    check(c, line == "login user=ibrahim api_token=[redacted] theme=dark",
          &"redact log line");

    // access policy + device decision table (printed for Python)
    var policy = sec_policy_new(&"vault-key");
    check(c, sec_policy_valid(&policy), &"policy default valid");
    check(c, !sec_backup_included(&policy,
          SEC_COMPARTMENT_SECRETS), &"secret backup excluded");
    check(c, !sec_backup_included(&policy,
          SEC_COMPARTMENT_SETTINGS), &"settings backup excluded default");
    policy.backup_excluded = false;
    check(c, sec_backup_included(&policy,
          SEC_COMPARTMENT_SETTINGS), &"settings backup allowed");
    check(c, !sec_backup_included(&policy,
          SEC_COMPARTMENT_SECRETS),
          &"this-device secret still excluded");
    policy.this_device_only = false;
    check(c, sec_backup_included(&policy,
          SEC_COMPARTMENT_SECRETS), &"transferable secret backup");
    var bad_policy = sec_policy_new(&"k");
    bad_policy.biometric_required = true;
    check(c, sec_policy_error(&bad_policy)
          == "biometric-required-without-strength",
          &"policy contradiction named");
    var passcode_policy = sec_policy_new(&"k");
    passcode_policy.access_class = SEC_ACCESS_WHEN_PASSCODE_SET;
    passcode_policy.backup_excluded = false;
    check(c, !sec_policy_valid(&passcode_policy),
          &"passcode-set backup incoherent");

    var bio_policy = sec_policy_new(&"bio-key");
    bio_policy.biometric_required = true;
    bio_policy.biometric_strength = 2;
    bio_policy.auth_validity_seconds = 60;
    bio_policy.hardware_backed_required = true;
    var device = sec_device_new(SEC_PLATFORM_ANDROID);
    device.keystore_available = true;
    device.device_unlocked = true;
    device.first_unlock_done = true;
    device.passcode_set = true;
    device.biometric_enrolled = true;
    device.biometric_strength = 2;
    device.hardware_backed_available = true;
    device.enrollment_version = 3;
    println("REF decide_ok=" + to_string(sec_policy_decision(
        &bio_policy, &device, 1000, 990, 3)));
    println("REF decide_stale_auth=" + to_string(
        sec_policy_decision(&bio_policy, &device, 1000, 900, 3)));
    println("REF decide_enrollment=" + to_string(
        sec_policy_decision(&bio_policy, &device, 1000, 990, 2)));
    var locked_device = ready_device();
    locked_device.device_unlocked = false;
    println("REF decide_locked=" + to_string(sec_policy_decision(
        &bio_policy, &locked_device, 1000, 990, 3)));
    var weak_device = ready_device();
    weak_device.biometric_strength = 1;
    weak_device.passcode_set = false;
    bio_policy.device_credential_allowed = false;
    println("REF decide_weak=" + to_string(sec_policy_decision(
        &bio_policy, &weak_device, 1000, 990, 3)));
    var no_keystore = ready_device();
    no_keystore.keystore_available = false;
    println("REF decide_no_keystore=" + to_string(
        sec_policy_decision(&bio_policy, &no_keystore, 1000,
                            990, 3)));
    // per-use authentication
    bio_policy.auth_validity_seconds = 0;
    check_int(c, sec_policy_decision(&bio_policy, &device,
              1000, 1000, 3), SEC_OK, &"per-use auth at moment");
    check_int(c, sec_policy_decision(&bio_policy, &device,
              1000, 999, 3), SEC_ERR_AUTH_REQUIRED,
              &"per-use auth stale by 1s");
    // after-first-unlock class
    var afu = sec_policy_new(&"afu-key");
    afu.access_class = SEC_ACCESS_AFTER_FIRST_UNLOCK;
    var before_first = ready_device();
    before_first.first_unlock_done = false;
    before_first.device_unlocked = false;
    check_int(c, sec_policy_decision(&afu, &before_first,
              1000, 0, 3), SEC_ERR_LOCKED, &"afu before first unlock");
    var after_first = ready_device();
    after_first.device_unlocked = false;
    check_int(c, sec_policy_decision(&afu, &after_first,
              1000, 0, 3), SEC_OK, &"afu after first unlock locked device");

    // keystore descriptor allowlist
    var info = SecKeystoreInfo {
        platform: SEC_PLATFORM_ANDROID,
        hardware_backed: true,
        secure_element: true,
        key_alias: "bio-key",
        algorithm: "AES-256-GCM"
    };
    check(c, sec_keystore_meets_policy(&bio_policy, &info),
          &"keystore meets policy");
    info.algorithm = "home-made-xor";
    check(c, !sec_keystore_meets_policy(&bio_policy, &info),
          &"invented cipher refused");
    check(c, sec_algorithm_allowed(&"AES256-GCM-HKDF-4KB"),
          &"encrypted-file algorithm allowed");

    // managed path: policy recorded, enrollment change destroys
    var managed = sec_vault_new(&"0123456789abcdef-salt");
    var policies = sec_policy_store_new();
    sec_unlock(&mut managed, true, 5000);
    var store_policy = sec_policy_new(&"bio-key");
    store_policy.biometric_required = true;
    store_policy.biometric_strength = 2;
    store_policy.auth_validity_seconds = 60;
    check_int(c, sec_managed_secret_put(&mut managed, &mut policies,
              &device, &"refresh_token", &"rt-1", &store_policy,
              5000, 0, 4990), SEC_OK, &"managed put");
    check_int(c, sec_backup_excluded_keys(&policies).len(), 1,
              &"backup excluded keys");
    let got = sec_managed_secret_get(&mut managed, &mut policies,
                                     &device, &"refresh_token",
                                     5010, 4990);
    check(c, got.ok && got.value == "rt-1", &"managed get");
    check_int(c, sec_managed_secret_get(&mut managed, &mut policies,
              &device, &"unmanaged", 5010, 4990).error,
              SEC_ERR_POLICY_DENIED, &"unmanaged secret refused");
    var changed = ready_device();
    changed.enrollment_version = 4;
    check_int(c, sec_on_enrollment_changed(&mut managed,
              &policies, 4), 1, &"enrollment invalidates count");
    check(c, !managed.unlocked, &"enrollment change locks");
    sec_unlock(&mut managed, true, 5100);
    check_int(c, sec_managed_secret_get(&mut managed, &mut policies,
              &changed, &"refresh_token", 5100, 5090).error,
              SEC_ERR_INVALIDATED, &"managed get invalidated");
    check_int(c, managed.secrets.len(), 0,
              &"invalidated secret destroyed");
    check_int(c, policies.entries.len(), 0,
              &"invalidated policy removed");

    // wipe paths
    sec_unlock(&mut vault, true, 6000);
    check_int(c, sec_wipe_secrets(&mut vault), 1, &"wipe secrets");
    check(c, !vault.unlocked, &"wipe locks");
    check(c, sec_error_name(SEC_ERR_AUTH_REQUIRED)
          == "auth-required", &"error name auth");
    check(c, sec_access_class_name(SEC_ACCESS_AFTER_FIRST_UNLOCK)
          == "after-first-unlock", &"access class name");
}

fn files_checks(c: &mut Counter) -> Unit {
    // sanitize: reserved names, bidi spoofing
    check(c, fsh_sanitize_filename(&"CON.txt") == "_CON.txt",
          &"reserved CON");
    check(c, fsh_sanitize_filename(&"nul") == "_nul",
          &"reserved nul");
    check(c, fsh_sanitize_filename(&"console.txt")
          == "console.txt", &"console not reserved");
    let spoof = "photo" + byte_string(226) + byte_string(128)
        + byte_string(174) + "gpj.exe";
    check(c, fsh_sanitize_filename(&spoof) == "photogpj.exe",
          &"bidi override stripped");
    // MIME strictness + table + UTI
    check(c, !fsh_mime_valid(&"-/-"), &"mime dash invalid");
    check(c, !fsh_mime_valid(&"image/.png"), &"mime dot subtype");
    check(c, !fsh_mime_valid(&"image/png."), &"mime trailing dot");
    check(c, fsh_mime_valid(&"application/vnd.example+json"),
          &"mime vendor ok");
    println("REF mime_heic=" + fsh_mime_for_name(&"IMG_1.HEIC"));
    println("REF mime_docx=" + fsh_mime_for_name(&"report.docx"));
    println("REF uti_pdf=" + fsh_uti_for_mime(&"application/pdf"));
    println("REF mime_uti=" + fsh_mime_for_uti(&"public.png"));
    check(c, fsh_uti_conforms(&"public.png", &"public.image"),
          &"uti png is image");
    check(c, fsh_uti_conforms(&"public.png", &"public.data"),
          &"uti png is data");
    check(c, !fsh_uti_conforms(&"public.png", &"public.text"),
          &"uti png not text");
    check(c, fsh_uti_for_mime(&"application/x-unknown") == "",
          &"uti unknown empty");

    // path helpers + strict safety
    check(c, fsh_dirname(&"a/b/c.txt") == "a/b", &"dirname");
    check(c, fsh_dirname(&"c.txt") == "", &"dirname root");
    check(c, fsh_join_path(&"docs", &"a.txt") == "docs/a.txt",
          &"join ok");
    check(c, fsh_join_path(&"docs", &"../evil") == "",
          &"join traversal refused");
    check(c, fsh_join_path(&"docs", &"sub/a.txt") == "",
          &"join nested name refused");
    check(c, fsh_is_child(&"docs", &"docs/a.txt"), &"is child");
    check(c, !fsh_is_child(&"docs", &"docs2/a.txt"),
          &"is child prefix trick");
    check(c, fsh_path_strictly_safe(&"docs/a.txt"), &"strict ok");
    check(c, !fsh_path_strictly_safe(&"docs/../a.txt"),
          &"strict dotdot refused");
    check(c, !fsh_path_strictly_safe(&"docs//a.txt"),
          &"strict empty segment refused");

    // area policy
    check(c, fsh_area_backup_included(FSH_AREA_DOCUMENTS),
          &"documents backed up");
    check(c, !fsh_area_backup_included(FSH_AREA_CACHE),
          &"cache not backed up");
    check(c, fsh_area_clear_on_launch(FSH_AREA_TEMP),
          &"temp cleared on launch");
    check(c, fsh_area_persistent(FSH_AREA_INBOX),
          &"inbox persistent");

    // store: eviction plan, rename conflict, copy check, quota
    var store = fsh_store_new(10000, 1000, 10000, 10000);
    fsh_put(&mut store, FSH_AREA_CACHE, &"old.bin", 600,
            &"application/octet-stream", 100);
    fsh_put(&mut store, FSH_AREA_CACHE, &"new.bin", 300,
            &"application/octet-stream", 200);
    let plan = fsh_cache_eviction_plan(&store, 500, &"incoming.bin");
    check_int(c, plan.len(), 1, &"eviction plan length");
    check(c, plan[0] == "old.bin", &"eviction plan LRU first");
    check_int(c, fsh_area_usage(&store, FSH_AREA_CACHE), 900,
          &"eviction plan does not mutate");
    println("REF quota_milli=" + to_string(
        fsh_quota_milli(&store, FSH_AREA_CACHE)));
    fsh_put(&mut store, FSH_AREA_DOCUMENTS, &"report.pdf", 5000,
            &"application/pdf", 300);
    check_int(c, fsh_rename(&mut store, FSH_AREA_DOCUMENTS,
              &"report.pdf", &"final.pdf", 400), FSH_OK,
          &"rename ok");
    fsh_put(&mut store, FSH_AREA_DOCUMENTS, &"other.pdf", 10,
            &"application/pdf", 500);
    check_int(c, fsh_rename(&mut store, FSH_AREA_DOCUMENTS,
              &"final.pdf", &"other.pdf", 600), FSH_ERR_CONFLICT,
          &"rename conflict");
    check_int(c, fsh_copy_check(&store, FSH_AREA_DOCUMENTS,
              &"final.pdf", FSH_AREA_CACHE, &"final.pdf"),
              FSH_ERR_OVER_QUOTA, &"copy too big for cache");
    check_int(c, fsh_copy_check(&store, FSH_AREA_DOCUMENTS,
              &"final.pdf", FSH_AREA_TEMP, &"final.pdf"), FSH_OK,
          &"copy fits temp");
    check_int(c, fsh_put(&mut store, FSH_AREA_DOCUMENTS,
              &"huge.bin", FSH_MAX_FILE_SIZE + 1,
              &"application/octet-stream", 700),
              FSH_ERR_BAD_INPUT, &"absurd size refused");

    // targets: negative size, payload totals
    var sheet = fsh_sheet_new();
    var patterns: List<String> = ["image/*", "text/plain"];
    fsh_add_target(&mut sheet, &"chat", &"Chat", &patterns, 1000);
    var pdf_patterns: List<String> = ["application/pdf"];
    fsh_add_target(&mut sheet, &"docs", &"Docs", &pdf_patterns, 0);
    check_int(c, fsh_eligible_targets(&sheet, &"image/png",
              0 - 5).len(), 0, &"negative size no targets");
    var payload = fsh_payload_new(&"Photos", &"see attached", &"");
    check_int(c, fsh_payload_add_attachment(&mut payload,
              &"a.png", &"image/png", 600, FSH_AREA_DOCUMENTS,
              &"a.png"), FSH_OK, &"payload add 1");
    fsh_payload_add_attachment(&mut payload, &"b.png",
        &"image/png", 600, FSH_AREA_DOCUMENTS, &"b.png");
    check_int(c, fsh_payload_total_bytes(&payload), 1212,
              &"payload total");
    check_int(c, fsh_check_share_payload(&sheet, &payload,
              &"chat"), FSH_ERR_TOO_BIG_FOR_TARGET,
          &"payload total over target limit");
    check_int(c, fsh_check_share_payload(&sheet, &payload,
              &"docs"), FSH_ERR_TARGET_REJECTS,
          &"payload type rejected");
    var empty_payload = fsh_payload_new(&"", &"", &"");
    check(c, fsh_payload_error(&empty_payload) == "empty-payload",
          &"empty payload named");
    var link_payload = fsh_payload_new(&"", &"",
                                       &"https://example.com/x");
    check_int(c, fsh_check_share_payload(&sheet, &link_payload,
              &"chat"), FSH_OK, &"link payload to chat");
    let attachment = fsh_attachment_for_file(&store,
        FSH_AREA_DOCUMENTS, &"final.pdf");
    check(c, attachment.found
          && attachment.attachment.mime == "application/pdf",
          &"attachment from store");
    check(c, !fsh_attachment_for_file(&store, FSH_AREA_DOCUMENTS,
          &"ghost.pdf").found, &"attachment missing");
    var cancelled = FshShareResult {
        outcome: FSH_SHARE_CANCELLED, target_id: "chat"
    };
    check(c, !fsh_share_result_valid(&cancelled),
          &"cancelled with target invalid");
    var completed_unknown = FshShareResult {
        outcome: FSH_SHARE_COMPLETED, target_id: ""
    };
    check(c, fsh_share_result_valid(&completed_unknown),
          &"completed unknown target valid");

    // picker model
    var picker_patterns: List<String> = ["image/*"];
    let picker = fsh_picker_new(FSH_PICKER_OPEN_MULTIPLE,
                                &picker_patterns, 3, 1000000);
    check(c, fsh_picker_error(&picker) == "", &"picker valid");
    var mimes: List<String> = ["image/png", "image/jpeg"];
    var sizes: List<Int> = [100, 200];
    check_int(c, fsh_picker_validate_selection(&picker, &mimes,
              &sizes), FSH_OK, &"picker selection ok");
    var bad_mimes: List<String> = ["application/pdf"];
    var bad_sizes: List<Int> = [100];
    check_int(c, fsh_picker_validate_selection(&picker,
              &bad_mimes, &bad_sizes), FSH_ERR_TARGET_REJECTS,
          &"picker selection wrong type");
    var no_mimes: List<String> = [];
    var no_sizes: List<Int> = [];
    check_int(c, fsh_picker_validate_selection(&picker,
              &no_mimes, &no_sizes), FSH_ERR_CANCELLED,
          &"picker empty is cancelled");
    var many_mimes: List<String> = [
        "image/png", "image/png", "image/png", "image/png"
    ];
    var many_sizes: List<Int> = [1, 1, 1, 1];
    check_int(c, fsh_picker_validate_selection(&picker,
              &many_mimes, &many_sizes), FSH_ERR_TOO_MANY,
          &"picker too many");
    check(c, fsh_save_suggested_name(&"../report.pdf",
          &"application/pdf") == "report.pdf",
          &"save name sanitized");
    check(c, fsh_save_suggested_name(&"report.png",
          &"application/pdf") == "", &"save name mismatch refused");

    // grants: expiry boundary, revoke-all, deleted file
    var grants = fsh_grants_new();
    let grant_id = fsh_grant(&mut grants, &store, &"chat",
        FSH_AREA_DOCUMENTS, &"final.pdf", true, false, 1000, 60);
    check(c, grant_id > 0, &"grant issued");
    check(c, fsh_grant_allows(&grants, grant_id, &"chat",
          FSH_AREA_DOCUMENTS, &"final.pdf", false, 1059),
          &"grant alive before expiry");
    check(c, !fsh_grant_allows(&grants, grant_id, &"chat",
          FSH_AREA_DOCUMENTS, &"final.pdf", false, 1060),
          &"grant dead at expiry");
    check_int(c, fsh_live_grant_count(&grants, 1000), 1,
          &"live grant count");
    check_int(c, fsh_revoke_all_grants_for_target(&mut grants,
              &"chat", 1000), 1, &"revoke all for target");
    check(c, !fsh_grant_allows_existing(&grants, &store, grant_id,
          &"chat", FSH_AREA_DOCUMENTS, &"final.pdf", false, 1000),
          &"revoked grant denied");
    let grant2 = fsh_grant(&mut grants, &store, &"docs",
        FSH_AREA_DOCUMENTS, &"other.pdf", true, false, 1000, 600);
    fsh_delete(&mut store, FSH_AREA_DOCUMENTS, &"other.pdf");
    check(c, !fsh_grant_allows_existing(&grants, &store, grant2,
          &"docs", FSH_AREA_DOCUMENTS, &"other.pdf", false, 1100),
          &"deleted file ends read grant");

    // bookmarks: identity-bound, persistable, revocable
    var bookmarks = fsh_bookmarks_new();
    let mark = fsh_bookmark_issue(&mut bookmarks, &store, &"docs",
        FSH_AREA_DOCUMENTS, &"final.pdf", true, false, true,
        1000, 0);
    check(c, mark > 0, &"bookmark issued");
    check(c, fsh_bookmark_allows(&bookmarks, &store, mark,
          &"docs", FSH_AREA_DOCUMENTS, &"final.pdf", false,
          999999), &"persistable bookmark no expiry");
    // Replace the file: same path, different identity.
    fsh_delete(&mut store, FSH_AREA_DOCUMENTS, &"final.pdf");
    fsh_put(&mut store, FSH_AREA_DOCUMENTS, &"final.pdf", 5000,
            &"application/pdf", 2000);
    check(c, !fsh_bookmark_allows(&bookmarks, &store, mark,
          &"docs", FSH_AREA_DOCUMENTS, &"final.pdf", false,
          3000), &"replaced file does not inherit bookmark");
    check_int(c, fsh_bookmark_revoke_all_for_target(&mut bookmarks,
              &"docs"), 1, &"bookmark revoke all");
    check_int(c, fsh_bookmark_issue(&mut bookmarks, &store,
              &"docs", FSH_AREA_DOCUMENTS, &"final.pdf", false,
              true, true, 1000, 0), 0 - FSH_ERR_GRANT_DENIED,
          &"write bookmark into documents denied");

    // links
    var allowed: List<String> = ["example.com"];
    println("REF link_host=" + fsh_link_host(
        &"https://Share.Example.com:443/s/abc"));
    check(c, fsh_link_allowed(&"https://share.example.com/s/abc",
          &allowed), &"subdomain allowed");
    check(c, !fsh_link_allowed(&"https://evil-example.com/s/abc",
          &allowed), &"lookalike host refused");
    check(c, !fsh_link_allowed(&"https://example.com.evil.com/s",
          &allowed), &"suffix host refused");
    check(c, fsh_link_error(&"http://example.com/s")
          == "not-https", &"http link refused");
    check(c, fsh_link_error(&"https://user@example.com/s")
          == "credentials-in-url", &"credential link refused");
    check(c, fsh_link_error(&"https://example.com/%2e%2e/secret")
          == "encoded-traversal", &"encoded traversal refused");
    check(c, fsh_deep_link_route(
          &"https://example.com/share/abc123?x=1", &allowed)
          == "share/abc123", &"deep link route");
    check(c, fsh_deep_link_route(&"https://example.com/",
          &allowed) == "", &"deep link no route");
    check(c, fsh_share_link(&"https://example.com/s/", &"abc-123")
          == "https://example.com/s/abc-123", &"share link built");
    check(c, fsh_share_link(&"https://example.com/s",
          &"../evil") == "", &"share link bad id refused");

    // streaming
    var stream = fsh_stream_new(1000, 256);
    check_int(c, fsh_stream_next_chunk(&stream), 256,
              &"stream first chunk");
    check_int(c, fsh_stream_advance(&mut stream, 256), FSH_OK,
              &"stream advance");
    check_int(c, fsh_stream_advance(&mut stream, 512),
              FSH_ERR_BAD_INPUT, &"stream oversize chunk refused");
    fsh_stream_pause(&mut stream);
    check_int(c, fsh_stream_advance(&mut stream, 10),
              FSH_ERR_STREAM_STATE, &"stream paused advance refused");
    fsh_stream_resume(&mut stream);
    check_int(c, fsh_stream_complete(&mut stream),
              FSH_ERR_STREAM_STATE, &"stream short complete refused");
    fsh_stream_advance(&mut stream, 256);
    fsh_stream_advance(&mut stream, 256);
    check_int(c, fsh_stream_next_chunk(&stream), 232,
              &"stream last chunk short");
    fsh_stream_advance(&mut stream, 232);
    println("REF stream_milli=" + to_string(
        fsh_stream_progress_milli(&stream)));
    check_int(c, fsh_stream_complete(&mut stream), FSH_OK,
              &"stream complete");
    var unknown = fsh_stream_new(0 - 1, 100);
    check_int(c, fsh_stream_progress_milli(&unknown), 0 - 1,
              &"unknown stream progress");
    fsh_stream_advance(&mut unknown, 100);
    check_int(c, fsh_stream_complete(&mut unknown), FSH_OK,
              &"unknown stream completes");
    println("REF chunk_count=" + to_string(
        fsh_chunk_count(1000, 256)));

    // symlinks
    var links = fsh_symlinks_new();
    check_int(c, fsh_symlink_add(&mut links, &"docs/link",
              &"real/docs"), FSH_OK, &"symlink add");
    check(c, fsh_resolve_with_symlinks(&links, &"docs/link/a.txt")
          == "real/docs/a.txt", &"symlink resolves child");
    check_int(c, fsh_symlink_add(&mut links, &"escape",
              &"../outside"), FSH_ERR_BAD_PATH,
          &"symlink escape refused");
    fsh_symlink_add(&mut links, &"loop-a", &"loop-b");
    fsh_symlink_add(&mut links, &"loop-b", &"loop-a");
    check(c, fsh_resolve_with_symlinks(&links, &"loop-a") == "",
          &"symlink loop refused");
    check(c, fsh_error_name(FSH_ERR_CANCELLED) == "cancelled",
          &"error name cancelled");
}

fn haptics_checks(c: &mut Counter) -> Unit {
    let err = hap_preset(&"error");
    let ahap = hap_pattern_to_ahap(&err);
    println("REF ahap=" + ahap);
    check(c, hap_ahap_valid(&ahap), &"ahap export valid");
    check_int(c, hap_ahap_event_count(&ahap), 3,
              &"ahap event count");
    let back = hap_ahap_to_pattern(&ahap);
    check(c, hap_pattern_same_shape(&back, &err),
          &"ahap roundtrip shape");
    check(c, back.name == "error", &"ahap roundtrip name");
    check(c, hap_ahap_representable(&ahap), &"ahap representable");
    // leading pause survives as first event time
    var lead = hap_pattern_new(&"lead");
    hap_pattern_add_pause(&mut lead, 100);
    hap_pattern_add(&mut lead, 50, 80, 40);
    let lead_back = hap_ahap_to_pattern(&hap_pattern_to_ahap(&lead));
    check(c, hap_pattern_same_shape(&lead_back, &lead),
          &"ahap leading pause roundtrip");
    // transient import with defaults
    let transient = "{\"Version\":1.0,\"Pattern\":[{\"Event\":"
        + "{\"Time\":0.0,\"EventType\":\"HapticTransient\"}}]}";
    let transient_pattern = hap_ahap_to_pattern(&transient);
    check(c, hap_pattern_valid(&transient_pattern),
          &"ahap transient imports");
    check_int(c, transient_pattern.segments[0].duration_ms, 30,
              &"ahap transient default duration");
    check_int(c, transient_pattern.segments[0].intensity, 100,
              &"ahap default intensity");
    check_int(c, transient_pattern.segments[0].sharpness, 50,
              &"ahap default sharpness");
    // structural refusals, each named
    check(c, hap_ahap_error(&"not json") == "invalid-json",
          &"ahap invalid json");
    check(c, hap_ahap_error(
          &"{\"Version\":2.0,\"Pattern\":[]}")
          == "unsupported-version", &"ahap version refused");
    check(c, hap_ahap_error(
          &"{\"Version\":1.0,\"Pattern\":[{\"Event\":{\"Time\":0,\"EventType\":\"HapticBogus\"}}]}")
          == "unknown-event-type", &"ahap event type refused");
    check(c, hap_ahap_error(
          &"{\"Version\":1.0,\"Pattern\":[{\"Event\":{\"Time\":0,\"EventType\":\"HapticContinuous\"}}]}")
          == "continuous-event-needs-duration",
          &"ahap continuous needs duration");
    check(c, hap_ahap_error(
          &"{\"Version\":1.0,\"Pattern\":[{\"Event\":{\"Time\":0,\"EventType\":\"HapticTransient\",\"EventParameters\":[{\"ParameterID\":\"HapticIntensity\",\"ParameterValue\":1.5}]}}]}")
          == "parameter-value-out-of-range",
          &"ahap intensity range");
    check(c, hap_ahap_error(
          &"{\"Version\":1.0,\"Pattern\":[{\"Event\":{\"Time\":0,\"EventType\":\"HapticTransient\",\"EventParameters\":[{\"ParameterID\":\"Bogus\",\"ParameterValue\":0.5}]}}]}")
          == "unknown-parameter-id", &"ahap parameter id refused");
    check(c, hap_ahap_error(
          &"{\"Version\":1.0,\"Pattern\":[{\"Event\":{\"Time\":0,\"EventType\":\"HapticTransient\",\"EventParameters\":[{\"ParameterID\":\"HapticIntensity\",\"ParameterValue\":0.5},{\"ParameterID\":\"HapticIntensity\",\"ParameterValue\":0.6}]}}]}")
          == "duplicate-parameter-id", &"ahap duplicate parameter");
    check(c, hap_ahap_error(
          &"{\"Version\":1.0,\"Pattern\":[{\"Event\":{\"Time\":0,\"EventType\":\"AudioCustom\"}}]}")
          == "audio-custom-needs-waveform-path",
          &"ahap audio custom path");
    // audio + curves validate but do not convert
    let audio = "{\"Version\":1.0,\"Pattern\":[{\"Event\":"
        + "{\"Time\":0,\"EventType\":\"AudioCustom\","
        + "\"EventWaveformPath\":\"hit.wav\"}}]}";
    check(c, hap_ahap_valid(&audio), &"ahap audio validates");
    check(c, !hap_ahap_representable(&audio),
          &"ahap audio not representable");
    check(c, !hap_pattern_valid(&hap_ahap_to_pattern(&audio)),
          &"ahap audio conversion refused whole");
    let curve = "{\"Version\":1.0,\"Pattern\":[{\"ParameterCurve\":"
        + "{\"ParameterID\":\"HapticIntensity\",\"Time\":0,"
        + "\"ParameterCurveControlPoints\":["
        + "{\"Time\":0,\"ParameterValue\":0.2},"
        + "{\"Time\":0.5,\"ParameterValue\":0.9}]}}]}";
    check(c, hap_ahap_valid(&curve), &"ahap curve validates");
    check(c, !hap_ahap_representable(&curve),
          &"ahap curve not representable");
    let bad_curve = "{\"Version\":1.0,\"Pattern\":[{\"ParameterCurve\":"
        + "{\"ParameterID\":\"HapticIntensity\",\"Time\":0,"
        + "\"ParameterCurveControlPoints\":["
        + "{\"Time\":0.5,\"ParameterValue\":0.2},"
        + "{\"Time\":0.1,\"ParameterValue\":0.9}]}}]}";
    check(c, hap_ahap_error(&bad_curve)
          == "curve-points-not-in-time-order",
          &"ahap curve order refused");
    // overlapping events refused
    let overlap = "{\"Version\":1.0,\"Pattern\":["
        + "{\"Event\":{\"Time\":0,\"EventType\":\"HapticContinuous\",\"EventDuration\":0.5}},"
        + "{\"Event\":{\"Time\":0.1,\"EventType\":\"HapticTransient\"}}]}";
    check(c, hap_ahap_valid(&overlap), &"ahap overlap validates");
    check(c, !hap_pattern_valid(&hap_ahap_to_pattern(&overlap)),
          &"ahap overlap conversion refused");
}

fn outside_trial(c: &mut Counter) -> Unit {
    // A developer flow using only public APIs, as an app would:
    // store a refresh token under a biometric policy, pick a
    // photo through the picker model, bookmark it, share it as
    // an attachment, stream it out, buzz with an imported AHAP.
    var vault = sec_vault_new(&"trial-salt-0123456789");
    var policies = sec_policy_store_new();
    var device = sec_device_new(SEC_PLATFORM_IOS);
    device.keystore_available = true;
    device.device_unlocked = true;
    device.first_unlock_done = true;
    device.passcode_set = true;
    device.biometric_enrolled = true;
    device.biometric_strength = 2;
    device.hardware_backed_available = true;
    device.secure_element_available = true;
    device.enrollment_version = 1;
    sec_unlock(&mut vault, true, 10000);
    var policy = sec_policy_new(&"refresh-key");
    policy.biometric_required = true;
    policy.biometric_strength = 2;
    policy.auth_validity_seconds = 300;
    policy.hardware_backed_required = true;
    check_int(c, sec_managed_secret_put(&mut vault, &mut policies,
              &device, &"refresh_token", &"rt-trial", &policy,
              10000, 0, 10000), SEC_OK, &"trial store token");
    sec_settings_put(&mut vault, &"theme", &"dark");

    var store = fsh_store_new(0, 1000000, 1000000, 1000000);
    var picker_patterns: List<String> = ["image/*"];
    let picker = fsh_picker_new(FSH_PICKER_OPEN,
                                &picker_patterns, 1, 5000000);
    var mimes: List<String> = ["image/jpeg"];
    var sizes: List<Int> = [204800];
    check_int(c, fsh_picker_validate_selection(&picker, &mimes,
              &sizes), FSH_OK, &"trial picker selection");
    fsh_put(&mut store, FSH_AREA_INBOX, &"picked/photo.jpg",
            204800, &"image/jpeg", 10000);
    var bookmarks = fsh_bookmarks_new();
    let mark = fsh_bookmark_issue(&mut bookmarks, &store,
        &"self", FSH_AREA_INBOX, &"picked/photo.jpg", true,
        false, true, 10000, 0);
    check(c, fsh_bookmark_allows(&bookmarks, &store, mark,
          &"self", FSH_AREA_INBOX, &"picked/photo.jpg", false,
          20000), &"trial bookmark allows");

    var sheet = fsh_sheet_new();
    var chat_patterns: List<String> = ["image/*", "text/plain"];
    fsh_add_target(&mut sheet, &"chat", &"Chat", &chat_patterns,
                   1000000);
    var payload = fsh_payload_new(&"Photo", &"from today", &"");
    let attachment = fsh_attachment_for_file(&store,
        FSH_AREA_INBOX, &"picked/photo.jpg");
    fsh_payload_add_attachment(&mut payload,
        &attachment.attachment.name,
        &attachment.attachment.mime,
        attachment.attachment.size, FSH_AREA_INBOX,
        &attachment.attachment.path);
    check_int(c, fsh_payload_eligible_targets(&sheet,
              &payload).len(), 1, &"trial share eligible");

    var stream = fsh_stream_new(204800, 65536);
    var sent = 0;
    while fsh_stream_next_chunk(&stream) > 0 {
        let chunk = fsh_stream_next_chunk(&stream);
        fsh_stream_advance(&mut stream, chunk);
        sent = sent + chunk;
    }
    check_int(c, sent, 204800, &"trial streamed bytes");
    check_int(c, fsh_stream_complete(&mut stream), FSH_OK,
              &"trial stream complete");

    let token = sec_managed_secret_get(&mut vault, &mut policies,
                                       &device, &"refresh_token",
                                       10100, 10000);
    check(c, token.ok && token.value == "rt-trial",
          &"trial token read back");

    var engine = hap_engine_new();
    hap_report_hardware(&mut engine, true, true);
    let imported = hap_ahap_to_pattern(
        &hap_pattern_to_ahap(&hap_preset(&"success")));
    let events = hap_play(&mut engine, &imported,
                          HAP_CATEGORY_NOTIFICATION, 50000);
    check(c, events.len() > 0, &"trial ahap buzz");
    println("outside trial ok");
}

fn main() -> Int {
    var c = Counter { passed: 0 };
    secure_checks(&mut c);
    files_checks(&mut c);
    haptics_checks(&mut c);
    outside_trial(&mut c);
    println("checks passed: " + to_string(c.passed));
    return 0;
}
'''


def run(cmd, cwd=None, env=None):
    result = subprocess.run(cmd, cwd=cwd, env=env,
                            capture_output=True, text=True)
    if result.returncode != 0:
        print(" ".join(map(str, cmd)))
        print(result.stdout)
        print(result.stderr, file=sys.stderr)
        sys.exit(1)
    return result.stdout


def main():
    env = dict(os.environ)
    env["PATH"] = str(Path.home() / ".cargo" / "bin") + ":" + env["PATH"]
    run(["cargo", "build"], cwd=ROOT, env=env)

    probe = ROOT / ".deepen11_probe.yev"
    try:
        probe.write_text(YEV_PROGRAM)
        with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
            exe = Path(td) / "deepen11"
            run([str(YEVC), "build", str(probe), "-o", str(exe)],
                cwd=ROOT)
            out = run([str(exe)])
    finally:
        probe.unlink(missing_ok=True)
    print(out)
    assert "FAIL:" not in out, "YEV checks failed"
    assert "outside trial ok" in out
    yev_checks = int(out.split("checks passed:")[1].split()[0])
    assert yev_checks >= 140, yev_checks

    refs = {}
    snapshot_lines = []
    in_snapshot = False
    for line in out.splitlines():
        if line == "REF snapshot_begin":
            in_snapshot = True
            continue
        if line == "REF snapshot_end":
            in_snapshot = False
            continue
        if in_snapshot:
            snapshot_lines.append(line)
        elif line.startswith("REF "):
            k, _, v = line[4:].partition("=")
            refs[k] = v
    ref_count = 0

    # --- snapshot checksum + content, independently
    assert snapshot_lines[0] == "YEVSEC1", snapshot_lines
    end_line = snapshot_lines[-1]
    assert end_line.startswith("END "), end_line
    prefix = "".join(line + "\n" for line in snapshot_lines[:-1])
    digest = hashlib.sha256(prefix.encode()).hexdigest()
    assert end_line[4:] == digest, (end_line, digest)
    import base64
    names = []
    for line in snapshot_lines[1:-1]:
        kind, key_b64, _value_b64 = line.split(" ")
        names.append((kind, base64.b64decode(key_b64).decode()))
    assert ("F", "credentials.json") not in names, names
    assert ("F", "diary.txt") in names, names
    assert ("S", "theme") in names, names
    ref_count += 4

    # --- integrity tags: field-split ambiguity must not collide
    assert refs["tag_a"] != refs["tag_b"], refs
    assert len(refs["tag_a"]) == 64
    ref_count += 2

    # --- redaction reference
    assert refs["redacted"] == (
        "login user=ibrahim api_token=[redacted] theme=dark"), refs
    ref_count += 1

    # --- policy decision table (SEC_* codes)
    expected = {
        "decide_ok": 0,             # SEC_OK
        "decide_stale_auth": 11,    # SEC_ERR_AUTH_REQUIRED
        "decide_enrollment": 13,    # SEC_ERR_INVALIDATED
        "decide_locked": 2,         # SEC_ERR_LOCKED
        "decide_weak": 12,          # SEC_ERR_AUTH_UNAVAILABLE
        "decide_no_keystore": 14,   # SEC_ERR_KEYSTORE_UNAVAILABLE
    }
    for key, want in expected.items():
        assert int(refs[key]) == want, (key, refs[key], want)
        ref_count += 1

    # --- MIME / UTI mapping references
    assert refs["mime_heic"] == "image/heic"
    assert refs["mime_docx"] == (
        "application/vnd.openxmlformats-officedocument"
        ".wordprocessingml.document")
    assert refs["uti_pdf"] == "com.adobe.pdf"
    assert refs["mime_uti"] == "image/png"
    ref_count += 4

    # --- quota / stream / chunk arithmetic
    assert int(refs["quota_milli"]) == 900 * 1000 // 1000
    assert int(refs["stream_milli"]) == 1000
    assert int(refs["chunk_count"]) == -(-1000 // 256)
    ref_count += 3

    # --- link parsing reference
    assert refs["link_host"] == "share.example.com"
    ref_count += 1

    # --- AHAP structure, parsed independently with json
    ahap = json.loads(refs["ahap"])
    assert ahap["Version"] == 1.0
    assert ahap["Metadata"]["Project"] == "error"
    events = [entry["Event"] for entry in ahap["Pattern"]]
    assert [e["EventType"] for e in events] == [
        "HapticContinuous"] * 3
    assert [e["Time"] for e in events] == [0.0, 0.14, 0.28]
    assert [e["EventDuration"] for e in events] == [0.08, 0.08, 0.12]
    for event in events:
        params = {p["ParameterID"]: p["ParameterValue"]
                  for p in event["EventParameters"]}
        assert params == {"HapticIntensity": 1.0,
                          "HapticSharpness": 0.3}, params
    ref_count += 6

    print(f"yev checks: {yev_checks}, python REF verifications: "
          f"{ref_count}")
    print("CHECK DEEPEN11 ENGINES PASSED")


if __name__ == "__main__":
    main()
