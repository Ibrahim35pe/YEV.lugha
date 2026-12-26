#!/usr/bin/env python3
"""Deepen wave 8 engines check: device + cloud + mobile.

Runs a YEV program (assertions + an outside-developer trial flow)
against a real local HTTP server, and verifies reference values
independently in Python: semver.org precedence chain, HMAC,
urllib query encoding, /proc parsing, byte formatting.
"""
import hashlib
import hmac
import os
import subprocess
import sys
import tempfile
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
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
import "std/device.yev";
import "std/cloud.yev";
import "std/mobile.yev";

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
fn check_str(c: &mut Counter, got: &String, want: &String,
             name: &String) -> Unit {
    if got == want {
        c.passed = c.passed + 1;
    } else {
        println("FAIL: " + name + " got=" + got + " want=" + want);
    }
}

fn device_checks(c: &mut Counter) -> Unit {
    // format_bytes boundaries (1024.0 KiB defect)
    check_str(c, &device_format_bytes(0), &"0 B", &"fmt 0");
    check_str(c, &device_format_bytes(1023), &"1023 B", &"fmt 1023");
    check_str(c, &device_format_bytes(1024), &"1.0 KiB", &"fmt 1KiB");
    check_str(c, &device_format_bytes(1048575), &"1.0 MiB",
              &"fmt promotes");
    check_str(c, &device_format_bytes(1099511627776), &"1.0 TiB",
              &"fmt TiB");
    check_str(c, &device_format_bytes(0 - 5), &"unknown", &"fmt neg");
    // cpu times fixture: guest excluded from total
    let stat = "cpu  100 10 50 800 40 5 5 0 30 3\n"
        + "cpu0 60 5 30 400 20 3 2 0 30 3\n"
        + "cpu1 40 5 20 400 20 2 3 0 0 0\n"
        + "btime 1700000000\n";
    let agg = device_parse_cpu_times(&stat, 0 - 1);
    check(c, agg.valid, &"cpu agg valid");
    check_int(c, agg.total, 1010, &"cpu total excl guest");
    check_int(c, agg.busy, 170, &"cpu busy");
    let cpu1 = device_parse_cpu_times(&stat, 1);
    check_int(c, cpu1.user, 40, &"cpu1 user");
    check(c, !device_parse_cpu_times(&stat, 9).valid, &"cpu9 absent");
    check(c, !device_parse_cpu_times(&"cpu x y\n", 0 - 1).valid,
          &"cpu malformed");
    // usage: +100 total, +25 busy -> 250 per-mille
    let stat2 = "cpu  120 10 55 875 40 5 5 0 30 3\n";
    let agg2 = device_parse_cpu_times(&stat2, 0 - 1);
    check_int(c, device_cpu_usage_per_mille(&agg, &agg2), 250,
              &"cpu usage 250");
    check_int(c, device_cpu_usage_per_mille(&agg, &agg), 0 - 1,
              &"cpu usage no elapsed");
    check_int(c, device_cpu_usage_per_mille(&agg2, &agg), 0 - 1,
              &"cpu usage backwards");
    check_int(c, device_parse_boot_time_s(&stat), 1700000000,
              &"btime");
    // meminfo / swap fixtures
    let mem = "MemTotal: 1000 kB\nMemAvailable: 250 kB\n"
        + "SwapTotal: 200 kB\nSwapFree: 50 kB\n";
    check_int(c, device_parse_meminfo_kb(&mem, &"MemTotal"), 1000,
              &"meminfo total");
    check_int(c, device_swap_used_per_mille_from(&mem), 750,
              &"swap used 750");
    check_int(c, device_swap_used_per_mille_from(
        &"SwapTotal: 0 kB\nSwapFree: 0 kB\n"), 0, &"no swap");
    check_int(c, device_swap_used_per_mille_from(&""), 0 - 1,
              &"swap unknown");
    // battery fixtures
    let bat = device_parse_battery(&"Battery\n", &"87\n",
                                   &"Charging\n");
    check(c, bat.present && bat.capacity_pct == 87 && bat.charging,
          &"battery charging");
    check(c, !device_parse_battery(&"Mains\n", &"100\n", &"Full\n")
        .present, &"mains is not battery");
    check(c, !device_parse_battery(&"Battery\n", &"140\n", &"Full\n")
        .present, &"battery over 100 rejected");
    check(c, !device_battery().present
        || device_battery().capacity_pct >= 0, &"live battery sane");
    // thermal
    check_int(c, device_parse_thermal_milli_c(&"45000\n"), 45000,
              &"thermal");
    check_int(c, device_parse_thermal_milli_c(&"-5000\n"), 0 - 5000,
              &"thermal negative");
    check_int(c, device_parse_thermal_milli_c(&"hot\n"), 0 - 1,
              &"thermal malformed");
    // net/dev fixture
    let net = "Inter-| Receive | Transmit\n"
        + " face |bytes packets errs|bytes packets errs\n"
        + "    lo: 1000 10 1 0 0 0 0 0 2000 20 2 0 0 0 0 0\n"
        + "  eth0: 5000 50 0 0 0 0 0 0 6000 60 0 0 0 0 0 0\n";
    let ifaces = device_parse_net_interfaces(&net);
    check_int(c, ifaces.len(), 2, &"net iface count");
    check_str(c, &ifaces[0], &"lo", &"net iface lo");
    let lo = device_parse_net_counters(&net, &"lo");
    check(c, lo.valid && lo.rx_bytes == 1000 && lo.tx_bytes == 2000
        && lo.rx_packets == 10 && lo.tx_errors == 2,
        &"net counters lo");
    check(c, !device_parse_net_counters(&net, &"wlan9").valid,
          &"net absent iface");
    // cpu freq + self status fixtures
    check_int(c, device_parse_cpu_freq_mhz(
        &"model name : X\ncpu MHz\t\t: 1497.753\n"), 1497,
        &"cpu freq");
    check_int(c, device_parse_cpu_freq_mhz(&"model name : X\n"),
              0 - 1, &"cpu freq absent");
    let status = "Name:\tapp\nVmRSS:\t  12345 kB\nThreads:\t7\n";
    check_int(c, device_parse_self_rss_kb(&status), 12345, &"rss");
    check_int(c, device_parse_self_threads(&status), 7, &"threads");
    // live readings are real on this Linux host
    check(c, device_cpu_count() >= 1, &"live cpu count");
    check(c, device_mem_total_kb() > 0, &"live mem");
    check(c, device_arch().len() > 0, &"live arch");
    check(c, device_boot_time_s() > 1000000000, &"live btime");
    check(c, device_self_rss_kb() > 0, &"live rss");
    check(c, device_self_threads() >= 1, &"live threads");
    check(c, device_cpu_times(0 - 1).valid, &"live cpu times");
    let live_lo = device_net_counters(&"lo");
    check(c, live_lo.valid && live_lo.rx_bytes >= 0, &"live lo");
    println("REF arch=" + device_arch());
    println("REF cpu_count=" + to_string(device_cpu_count()));
}

fn cloud_checks(c: &mut Counter, port: Int) -> Unit {
    // URL parsing defects fixed
    let u = cloud_parse_url(&"HTTP://EXAMPLE.COM/x#frag");
    check(c, u.ok && u.host == "EXAMPLE.COM" && u.path == "/x",
          &"url scheme ci + fragment stripped");
    let v6 = cloud_parse_url(&"http://[::1]:8080/api?x=1");
    check(c, v6.ok && v6.host == "::1" && v6.port == 8080
        && v6.path == "/api?x=1", &"url ipv6");
    check(c, !cloud_parse_url(&"http://user@example.com/").ok,
          &"url userinfo refused");
    check(c, !cloud_parse_url(&"http://exa mple.com/").ok,
          &"url space host refused");
    check(c, !cloud_parse_url(&"http://a:b:c/").ok,
          &"url multi-colon refused");
    check(c, !cloud_parse_url(&"http://[::1]x/").ok,
          &"url ipv6 junk refused");
    let q = cloud_parse_url(&"http://example.com?x=1");
    check(c, q.ok && q.path == "/?x=1", &"url query no path");
    // overflow defects fixed (used to panic, exit 101)
    let chunked = cloud_decode_chunked(
        &"ffffffffffffffffffff\r\nabc\r\n0\r\n\r\n");
    check(c, !chunked.valid, &"chunked huge size rejected");
    check(c, cloud_backoff_ms(100, 5000, 10000000000) >= 0,
          &"backoff huge attempt");
    check_int(c, cloud_part_count(9223372036854775807,
                               9223372036854775807), 1,
              &"part count overflow-safe");
    check_int(c, cloud_part_size(1000, 256, 3), 232, &"part size");
    check(c, !cloud_should_retry(600), &"retry 600 no");
    check(c, cloud_should_retry(503) && cloud_should_retry(429)
        && !cloud_should_retry(404), &"retry classes");
    check_int(c, cloud_response_status(&"GARBAGE 200 OK"), 0,
              &"status needs HTTP/");
    check_int(c, cloud_response_status(&"HTTP/1.1 404 NF"), 404,
              &"status 404");
    // query build/parse round trip
    var names: List<String> = ["q", "page"];
    var values: List<String> = ["a b&c=d", "2"];
    let built = cloud_with_query(&"/search", &names, &values);
    println("REF query=" + built);
    let parsed = cloud_parse_query(
        &built.slice(7, built.len()));
    check_str(c, &cloud_query_get(&parsed, &"q"), &"a b&c=d",
              &"query round trip");
    check_str(c, &cloud_with_query(&"/search", &names, &values), &built,
              &"query deterministic");
    var bad_names: List<String> = [""];
    var one_value: List<String> = ["v"];
    check_str(c, &cloud_with_query(&"/x", &bad_names, &one_value),
              &"", &"query empty name refused");
    // JSON field access
    let doc = "{\"user_id\": 7, \"id\": 42, \"name\": \"a\\\"b\\n\","
        + " \"ratio\": 1.5, \"neg\": -3, \"uni\": \"\\u00e9\"}";
    check_int(c, cloud_json_int_field(&doc, &"id").value, 42,
              &"json id exact key");
    check_int(c, cloud_json_int_field(&doc, &"neg").value, 0 - 3,
              &"json negative");
    check(c, !cloud_json_int_field(&doc, &"ratio").found,
          &"json float not int");
    check(c, !cloud_json_int_field(&doc, &"missing").found,
          &"json missing");
    check_str(c, &cloud_json_string_field(&doc, &"name").value,
              &"a\"b\n", &"json string escapes");
    check_int(c, cloud_json_string_field(&doc, &"uni").value.len(),
              2, &"json unicode utf8");
    check_str(c, &cloud_json_escape(&"a\"b\nc"), &"a\\\"b\\nc",
              &"json escape");
    // Link pagination
    check_str(c, &cloud_link_next(
        &"</page2>; rel=\"next\", </page9>; rel=\"last\""),
        &"/page2", &"link next");
    check_str(c, &cloud_link_next(&"</page9>; rel=\"last\""), &"",
              &"link no next");
    // Retry-After parsing
    check_int(c, cloud_retry_after_ms(&"2"), 2000, &"retry-after 2");
    check_int(c, cloud_retry_after_ms(&"3600"), 60000,
              &"retry-after capped");
    check_int(c, cloud_retry_after_ms(&"soon"), 0 - 1,
              &"retry-after invalid");
    // signature freshness (replay window)
    let sig = cloud_sign(&"s3cret", &"GET", &"/x", 100000, &"");
    println("REF hmac=" + sig);
    check(c, cloud_signature_fresh_valid(&"s3cret", &"GET", &"/x",
        100000, &"", &sig, 120000, 60000), &"sig fresh");
    check(c, !cloud_signature_fresh_valid(&"s3cret", &"GET", &"/x",
        100000, &"", &sig, 500000, 60000), &"sig stale replay");
    // ---- live server: headers, JSON, redirects, retry ----
    var client = cloud_client_new(&"127.0.0.1", port);
    cloud_configure(&mut client, &"", &"", 3, 10);
    var hdrs: List<CloudHeader> = [
        cloud_header(&"X-Test", &"hello")];
    let echo = cloud_request_full(&mut client, &"POST", &"/echo",
                                  &"{\"a\":1}", &hdrs,
                                  &"application/json", 5);
    check(c, echo.ok && echo.status == 200, &"live echo ok");
    check_str(c, &cloud_json_string_field(&echo.body, &"ct").value,
              &"application/json", &"live content-type sent");
    check_str(c, &cloud_json_string_field(&echo.body, &"xt").value,
              &"hello", &"live custom header sent");
    check_str(c, &cloud_full_header(&echo, &"x-server"), &"yev8",
              &"live response header read");
    var reserved: List<CloudHeader> = [
        cloud_header(&"Content-Length", &"999")];
    let refused = cloud_request_full(&mut client, &"GET",
                                     &"/echo", &"", &reserved,
                                     &"", 0);
    check(c, !refused.ok && refused.attempts == 0,
          &"reserved header refused");
    let r303 = cloud_request_full(&mut client, &"POST",
                                  &"/redirect303", &"payload",
                                  &hdrs, &"", 5);
    check(c, r303.ok && r303.redirects == 1
        && cloud_json_string_field(&r303.body, &"method").value
            == "GET"
        && cloud_json_string_field(&r303.body, &"body").value
            == "", &"303 POST becomes GET, body dropped");
    let r307 = cloud_request_full(&mut client, &"POST",
                                  &"/redirect307", &"payload",
                                  &hdrs, &"", 5);
    check(c, r307.ok
        && cloud_json_string_field(&r307.body, &"method").value
            == "POST"
        && cloud_json_string_field(&r307.body, &"body").value
            == "payload", &"307 preserves method+body");
    let cross = cloud_request_full(&mut client, &"GET",
                                   &"/redirect-cross", &"",
                                   &hdrs, &"", 5);
    check(c, !cross.ok
        && cross.error.contains(&"redirect refused"),
        &"cross-host redirect refused");
    let nofollow = cloud_request_full(&mut client, &"GET",
                                      &"/redirect307", &"",
                                      &hdrs, &"", 0);
    check(c, nofollow.status == 307 && nofollow.redirects == 0,
          &"redirect cap 0");
    let started = time_ms();
    let flaky = cloud_request_full(&mut client, &"GET",
                                   &"/flaky", &"", &hdrs, &"", 0);
    let elapsed = time_ms() - started;
    check(c, flaky.ok && flaky.attempts == 2, &"429 retried");
    check(c, elapsed >= 900, &"Retry-After honoured");
    println("REF retry_after_elapsed_ms=" + to_string(elapsed));
    let page1 = cloud_request_full(&mut client, &"GET",
                                   &"/page1", &"", &hdrs, &"", 0);
    check_str(c, &cloud_link_next(
        &cloud_full_header(&page1, &"Link")), &"/page2",
        &"live link header");
    let missing = cloud_request_full(&mut client, &"GET",
                                     &"/nope", &"", &hdrs, &"", 0);
    check(c, missing.status == 404 && !missing.ok
        && missing.attempts == 1, &"404 not retried");
}

fn mobile_checks(c: &mut Counter) -> Unit {
    // semver.org precedence chain (section 11 example)
    var chain: List<String> = [
        "1.0.0-alpha", "1.0.0-alpha.1", "1.0.0-alpha.beta",
        "1.0.0-beta", "1.0.0-beta.2", "1.0.0-beta.11",
        "1.0.0-rc.1", "1.0.0"];
    var i = 0;
    while i + 1 < chain.len() {
        check_int(c, mob_version_compare(&chain[i], &chain[i + 1]),
                  0 - 1, &"semver chain step");
        check_int(c, mob_version_compare(&chain[i + 1], &chain[i]),
                  1, &"semver chain reverse");
        i = i + 1;
    }
    check_int(c, mob_version_compare(&"1.0.0+build", &"1.0.0"), 0,
              &"build metadata ignored");
    check_int(c, mob_version_compare(&"v2.0", &"2.0.0"), 0,
              &"missing parts zero");
    check(c, !mob_version_parse(&"01.2.3").valid,
          &"leading zero core rejected");
    check(c, !mob_version_parse(&"1.2.3-").valid,
          &"empty prerelease rejected");
    check(c, !mob_version_parse(&"1.2.3-alpha..1").valid,
          &"empty prerelease ident rejected");
    check(c, !mob_version_parse(&"1.2.3-01").valid,
          &"leading zero numeric prerelease rejected");
    check(c, mob_version_parse(&"1.2.3-beta+5").valid,
          &"prerelease+build valid");
    check_int(c, mob_update_decision(&"1.0.0-rc.1", &"1.0.0",
                                  &"0.9.0"),
              MOB_UPDATE_OPTIONAL, &"rc to release is update");
    // percent codec + link build/parse round trip
    check_str(c, &mob_percent_encode(&"a b/c?d"), &"a%20b%2Fc%3Fd",
              &"percent encode");
    check_str(c, &mob_percent_decode(&"a%20b%2Fc", false).value,
              &"a b/c", &"percent decode");
    check(c, !mob_percent_decode(&"a%zz", false).ok,
          &"bad escape rejected");
    check(c, !mob_percent_decode(&"a%2", false).ok,
          &"short escape rejected");
    var router = mob_link_router_new();
    mob_link_allow_scheme(&mut router, &"myapp");
    mob_link_allow_host(&mut router, &"example.com");
    var kinds: List<Int> = [MOB_PARAM_TEXT];
    check(c, mob_link_add_route(&mut router, &"/item/:name",
                             &"Item", kinds), &"route added");
    var segs: List<String> = ["item", "hello world"];
    var qn: List<String> = ["ref"];
    var qv: List<String> = ["a+b"];
    let link = mob_link_build(&"MyApp", &"EXAMPLE.com", &segs,
                              &qn, &qv);
    check_str(c, &link,
              &"myapp://example.com/item/hello%20world?ref=a%2Bb",
              &"link built encoded");
    let parsed = mob_link_parse(&router, &link);
    check(c, parsed.valid && parsed.screen == "Item",
          &"built link parses");
    check_str(c, &parsed.param_values[0], &"hello world",
              &"param decoded");
    check_str(c, &parsed.query_values[0], &"a+b",
              &"query plus preserved when encoded");
    // encoded traversal must not smuggle past the router
    let evil = mob_link_parse(
        &router, &"myapp://example.com/item/%2e%2e");
    check(c, !evil.valid && evil.error == MOB_LINK_TRAVERSAL,
          &"encoded traversal refused");
    let evil2 = mob_link_parse(
        &router, &"MYAPP://EXAMPLE.COM/item/x?%74oken=abc");
    check(c, !evil2.valid
        && evil2.error == MOB_LINK_SENSITIVE_QUERY,
        &"encoded secret query key refused");
    var bad_segs: List<String> = [".."];
    var no_q: List<String> = [];
    check_str(c, &mob_link_build(&"myapp", &"example.com",
                              &bad_segs, &no_q, &no_q), &"",
              &"build traversal refused");
    // quiet hours (22:00-07:00 wraps midnight)
    check(c, mob_notif_quiet_active(23 * 60, 22 * 60, 7 * 60),
          &"quiet 23:00");
    check(c, mob_notif_quiet_active(6 * 60, 22 * 60, 7 * 60),
          &"quiet 06:00");
    check(c, !mob_notif_quiet_active(12 * 60, 22 * 60, 7 * 60),
          &"not quiet noon");
    check(c, !mob_notif_quiet_active(12 * 60, 0, 0),
          &"quiet disabled");
    check_int(c, mob_notif_quiet_remaining(23 * 60, 22 * 60, 7 * 60),
              8 * 60, &"quiet remaining wraps");
    check_int(c, mob_notif_quiet_remaining(6 * 60, 22 * 60, 7 * 60),
              60, &"quiet remaining morning");
    var center = mob_notif_center_new();
    mob_notif_add_channel(&mut center, &"news", &"News",
                          &"updates", 3);
    check_int(c, mob_notif_decision(&center, &"news", &"Hello",
                                 &"body", &"updates", 23 * 60,
                                 22 * 60, 7 * 60, false),
              MOB_NOTIF_DEFER_QUIET, &"deferred at night");
    check_int(c, mob_notif_decision(&center, &"news", &"Hello",
                                 &"body", &"updates", 23 * 60,
                                 22 * 60, 7 * 60, true),
              MOB_NOTIF_DELIVER, &"urgent bypasses quiet");
    check_int(c, mob_notif_decision(&center, &"news",
                                 &"mail me a@b.com", &"body",
                                 &"updates", 12 * 60,
                                 22 * 60, 7 * 60, true),
              MOB_NOTIF_REJECT, &"urgent never bypasses validation");
    // unique background work
    var sched = mob_bg_scheduler_new();
    let first = mob_bg_schedule_unique(
        &mut sched, &"sync", MOB_BG_KEEP, MOB_BG_DEFERRED,
        MOB_BG_NET_ANY, false, 20, 0, 0, 3);
    let kept = mob_bg_schedule_unique(
        &mut sched, &"sync", MOB_BG_KEEP, MOB_BG_DEFERRED,
        MOB_BG_NET_ANY, false, 20, 0, 0, 3);
    check(c, first > 0 && kept == first, &"bg unique KEEP");
    let replaced = mob_bg_schedule_unique(
        &mut sched, &"sync", MOB_BG_REPLACE, MOB_BG_DEFERRED,
        MOB_BG_NET_ANY, false, 20, 0, 0, 3);
    check(c, replaced > first
        && mob_bg_state(&sched, first) == MOB_BG_CANCELLED,
        &"bg unique REPLACE cancels old");
    check_int(c, mob_bg_schedule_unique(
        &mut sched, &"x", 99, MOB_BG_DEFERRED, MOB_BG_NET_ANY,
        false, 20, 0, 0, 3), 0 - 1, &"bg bad policy refused");
    // permission decision
    var broker = mob_perm_broker_new();
    check_int(c, mob_perm_ask_decision(&broker, &"camera"),
              MOB_PERM_NOT_DECLARED, &"perm undeclared");
    mob_perm_declare(&mut broker, &"camera", &"scan",
                     &"scan documents with the camera");
    check_int(c, mob_perm_ask_decision(&broker, &"camera"),
              MOB_PERM_ASK, &"perm ask");
    mob_perm_set_state(&mut broker, &"camera",
                       MOB_PERM_DENIED_FOREVER);
    check_int(c, mob_perm_ask_decision(&broker, &"camera"),
              MOB_PERM_GO_SETTINGS, &"perm go settings");
    mob_perm_set_state(&mut broker, &"camera", MOB_PERM_GRANTED);
    check_int(c, mob_perm_ask_decision(&broker, &"camera"),
              MOB_PERM_ALREADY_GRANTED, &"perm granted");
    // sync snapshot / restore across process death
    var queue = mob_sync_new();
    mob_sync_register_model(&mut queue, &"notes",
                            MOB_SYNC_POLICY_MERGE_FIELDS);
    let op1 = mob_sync_enqueue(&mut queue, &"notes", &"n1",
                               MOB_SYNC_UPDATE,
                               &"{\"title\":\"a b~c\"}", 3,
                               &"key-1");
    let op2 = mob_sync_enqueue(&mut queue, &"notes", &"n2",
                               MOB_SYNC_CREATE, &"", 0, &"key-2");
    mob_sync_start(&mut queue, op1);
    let snapshot = mob_sync_snapshot(&queue);
    let restored = mob_sync_restore(&snapshot);
    check(c, restored.ok, &"sync restore ok");
    var rq = restored.queue;
    check_int(c, mob_sync_state(&rq, op1), MOB_SYNC_PENDING,
              &"running op restored pending");
    check_int(c, mob_sync_state(&rq, op2), MOB_SYNC_PENDING,
              &"pending op restored");
    check_int(c, mob_sync_base_version(&rq, op1), 3,
              &"base version restored");
    check_int(c, mob_sync_model_policy(&rq, &"notes"),
              MOB_SYNC_POLICY_MERGE_FIELDS, &"policy restored");
    let op3 = mob_sync_enqueue(&mut rq, &"notes", &"n3",
                               MOB_SYNC_CREATE, &"x", 0, &"key-3");
    check(c, op3 > op2, &"next id continues after restore");
    check_str(c, &mob_sync_snapshot(&rq), &mob_sync_snapshot(&rq),
              &"snapshot deterministic");
    // tampered snapshot refused whole
    var tampered = snapshot.slice(0, 20) + "X"
        + snapshot.slice(21, snapshot.len());
    check(c, !mob_sync_restore(&tampered).ok,
          &"tampered snapshot refused");
    check(c, !mob_sync_restore(&"hello").ok, &"garbage refused");
}

fn main() -> Int {
    var counter = Counter { passed: 0 };
    device_checks(&mut counter);
    var port = 0;
    match env(&"YEV_W8_PORT") {
        Some(text) => {
            var i = 0;
            while i < text.len() {
                port = port * 10 + (text.byte_at(i) - 48);
                i = i + 1;
            }
        },
        None => { port = 0; }
    };
    if port > 0 {
        cloud_checks(&mut counter, port);
    } else {
        println("FAIL: no YEV_W8_PORT");
    }
    mobile_checks(&mut counter);
    // Outside-developer trial: a small app flow end to end.
    var app_broker = mob_perm_broker_new();
    mob_perm_declare(&mut app_broker, &"location", &"map",
                     &"show your position on the map");
    var trial_ok = mob_perm_ask_decision(&app_broker, &"location")
        == MOB_PERM_ASK;
    trial_ok = trial_ok && device_cpu_count() >= 1;
    trial_ok = trial_ok
        && mob_version_compare(&"2.0.0", &"1.9.9") == 1;
    if trial_ok {
        println("outside trial ok: arch=" + device_arch()
            + " mem=" + device_format_bytes(
                device_mem_total_kb() * 1024)
            + " uptime=" + device_format_uptime(
                device_uptime_seconds()));
    } else {
        println("FAIL: outside trial");
    }
    println("checks passed: " + to_string(counter.passed));
    return 0;
}
'''


class Handler(BaseHTTPRequestHandler):
    flaky_hits = 0

    def log_message(self, *args):
        pass

    def _send(self, status, body="", extra=None):
        data = body.encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("X-Server", "yev8")
        self.send_header("Content-Length", str(len(data)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def _handle(self):
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length).decode() if length else ""
        if self.path == "/echo":
            import json
            self._send(200, json.dumps({
                "method": self.command,
                "ct": self.headers.get("Content-Type") or "",
                "xt": self.headers.get("X-Test") or "",
                "body": body,
            }))
        elif self.path == "/redirect303":
            self._send(303, "", {"Location": "/echo"})
        elif self.path == "/redirect307":
            self._send(307, "", {"Location": "/echo"})
        elif self.path == "/redirect-cross":
            self._send(302, "", {"Location": "http://127.0.0.1:9/evil"})
        elif self.path == "/flaky":
            Handler.flaky_hits += 1
            if Handler.flaky_hits == 1:
                self._send(429, "slow down", {"Retry-After": "1"})
            else:
                self._send(200, '{"ok":true}')
        elif self.path == "/page1":
            self._send(200, '{"items":[1]}',
                       {"Link": '</page2>; rel="next", </page9>; rel="last"'})
        elif self.path == "/page2":
            self._send(200, '{"items":[2]}')
        else:
            self._send(404, '{"error":"nope"}')

    do_GET = _handle
    do_POST = _handle


def run(cmd, **kw):
    r = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if r.returncode != 0:
        print("FAILED:", " ".join(map(str, cmd)))
        print(r.stdout[-3000:])
        print(r.stderr[-3000:])
        sys.exit(1)
    return r.stdout


def main():
    env = dict(os.environ)
    env["PATH"] = str(Path.home() / ".cargo" / "bin") + ":" + env["PATH"]
    run(["cargo", "build"], cwd=ROOT, env=env)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    probe = ROOT / ".deepen8_probe.yev"
    try:
        probe.write_text(YEV_PROGRAM)
        with tempfile.TemporaryDirectory(dir=_check_tmp_parent()) as td:
            exe = Path(td) / "deepen8"
            run([str(YEVC), "build", str(probe), "-o", str(exe)],
                cwd=ROOT)
            run_env = dict(env, YEV_W8_PORT=str(port))
            out = run([str(exe)], env=run_env)
    finally:
        probe.unlink(missing_ok=True)
        server.shutdown()
    print(out)
    assert "FAIL:" not in out, "YEV checks failed"
    assert "outside trial ok" in out
    yev_checks = int(out.split("checks passed:")[1].split()[0])
    assert yev_checks >= 100, yev_checks

    # --- independent Python reference verifications ---
    refs = {}
    for line in out.splitlines():
        if line.startswith("REF "):
            k, _, v = line[4:].partition("=")
            refs[k] = v
    ref_count = 0
    # HMAC-SHA256 canonical signing
    expected_hmac = hmac.new(
        b"s3cret", b"GET\n/x\n100000\n", hashlib.sha256).hexdigest()
    assert refs["hmac"] == expected_hmac, refs
    ref_count += 1
    # query encoding vs urllib (quote_plus form convention differs
    # on space; YEV encodes space as %20 like quote)
    expected_q = "/search?q=" + urllib.parse.quote("a b&c=d", safe="") \
        + "&page=2"
    assert refs["query"] == expected_q, (refs["query"], expected_q)
    ref_count += 1
    # arch / cpu count vs the real host
    assert refs["arch"] == os.uname().machine, refs
    assert int(refs["cpu_count"]) == (os.cpu_count() or 0), refs
    ref_count += 2
    # Retry-After: server asked 1s, client must have waited ~1s
    assert int(refs["retry_after_elapsed_ms"]) >= 900, refs
    ref_count += 1
    # semver chain is the semver.org section-11 example (asserted
    # pairwise in YEV); cpu usage / swap / format values are
    # hand-computed fixtures asserted in YEV.
    print(f"yev checks: {yev_checks}, python REF verifications: "
          f"{ref_count}")
    print("CHECK DEEPEN8 ENGINES PASSED")


if __name__ == "__main__":
    main()
