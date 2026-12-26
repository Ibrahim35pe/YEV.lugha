#!/usr/bin/env python3
"""Closure pass check: yev.log + yev.test (spec chapter 20.15).

Probes the catalog surface -- Logger.trace/debug/info/warn/
error, Metrics.counter/gauge/histogram, Trace.start/span/
end, secret redaction, test/suite, assertTrue/assertFalse/
assertEqual/assertThrows/assertSnapshot, propertyTest,
fuzz, benchmark, mock<T>, fake<T>, fixture -- and compares
results against Python references (hand-written redaction
table, Prometheus histogram_quantile interpolation, Luhn,
statistics for benchmark stats, brute-force shrink minimum,
json.loads for log/OTLP exports). Ends with an outside-
developer trial (examples/log_test_catalog.yev), a
`yevc test` runner trial including a panic-expectation
file, a libc-linker rerun, and an AArch64 emission+assembly
check when clang is available.

AArch64 execution needs a device/emulator and is
assembly-verified only, as in earlier closure passes.
"""
import json
import os
import re
import shutil
import statistics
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
REF_COUNT = [0]
CHECK_COUNT = [0]


def run(cmd, timeout=300, env=None, cwd=None):
    full_env = dict(os.environ)
    if env:
        full_env.update(env)
    r = subprocess.run(cmd, capture_output=True, text=True,
                       timeout=timeout, env=full_env, cwd=cwd)
    return r


def run_ok(cmd, timeout=300, env=None, cwd=None):
    r = run(cmd, timeout=timeout, env=env, cwd=cwd)
    if r.returncode != 0:
        print("FAILED:", " ".join(map(str, cmd)))
        print(r.stdout[-6000:])
        print(r.stderr[-6000:])
        sys.exit(1)
    return r


def exact(name, got, want):
    REF_COUNT[0] += 1
    if got != want:
        print(f"REF MISMATCH {name}: yev={got!r} reference={want!r}")
        sys.exit(1)


def check(name, cond):
    CHECK_COUNT[0] += 1
    if not cond:
        print(f"CHECK FAILED {name}")
        sys.exit(1)


def parse_kv(out):
    kv = {}
    for line in out.splitlines():
        if "=" in line and not line.startswith((" ", "#")):
            k, _, v = line.partition("=")
            kv[k.strip()] = v
    return kv


# ----------------------------------------------------------------
# Reference tables (written from the spec, not from the code)
# ----------------------------------------------------------------

REDACT_CASES = [
    ("login password=hunter2 user=ibrahim",
     "login password=[redacted] user=ibrahim"),
    ('{"password": "hunter2", "user": "x"}',
     '{"password": "[redacted]", "user": "x"}'),
    ("Authorization: Bearer abc123def",
     "Authorization: [redacted]"),
    ("authorization=Basic dXNlcjpwYXNz",
     "authorization=[redacted]"),
    ("Bearer abc123def456 standalone",
     "Bearer [redacted] standalone"),
    ("https://user:hunter2@example.com/path?x=1",
     "https://user:[redacted]@example.com/path?x=1"),
    ("api_token=abc123 other=1 author=ibrahim",
     "api_token=[redacted] other=1 author=ibrahim"),
    ("pin=1234 pine=tree otp: 999888",
     "pin=[redacted] pine=tree otp: [redacted]"),
    ("mail ibrahim@example.com at 12:30",
     "mail [email] at 12:30"),
    ("mail first.last+tag@example.co.uk end",
     "mail [email] end"),
    ("card 4242 4242 4242 4242 end", "card [card] end"),
    ("card 4242 4242 4242 4241 end",
     "card 4242 4242 4242 4241 end"),
    ("ts=1766700000123 id=1234567890123",
     "ts=1766700000123 id=1234567890123"),
    ("jwt eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.signaturepart ok",
     "jwt [redacted] ok"),
    ("the basic idea is simple", "the basic idea is simple"),
    ("tokenizer=fast authToken=abc123",
     "tokenizer=fast authToken=[redacted]"),
    ("password = 'hunter 2' done",
     "password = '[redacted]' done"),
    ("x-api-key: abc123", "x-api-key: [redacted]"),
    ("session_id=abc123 theme=dark",
     "session_id=[redacted] theme=dark"),
    ("monkey=banana keyboard=us",
     "monkey=banana keyboard=us"),
    ("client_secret=shh grant_type=client_credentials",
     "client_secret=[redacted] grant_type=client_credentials"),
    ("normal log line, nothing secret",
     "normal log line, nothing secret"),
    ("token=[redacted] again", "token=[redacted] again"),
    ("Bearer [redacted] again", "Bearer [redacted] again"),
]

KEY_CASES = [
    ("password", True), ("Password", True),
    ("authToken", True), ("api_key", True),
    ("x-api-key", True), ("APIKey", True),
    ("author", False), ("monkey", False),
    ("keyboard", False), ("tokenizer", False),
    ("user", False), ("session_id", True),
    ("private_key", True), ("public_key", False),
    ("otp_code", True), ("pin", True),
    ("shipping", False), ("author_token", True),
]


def prom_histogram_quantile_milli(bounds, counts, p_milli):
    """Prometheus histogram_quantile, per-mille in/out."""
    total = sum(counts)
    if total == 0:
        return -1
    rank = p_milli / 1000 * total
    cumulative = 0
    for b, bound in enumerate(bounds):
        prev = cumulative
        cumulative += counts[b]
        if cumulative >= rank:
            start = bounds[b - 1] if b > 0 else 0
            in_bucket = cumulative - prev
            if in_bucket == 0:
                return bound * 1000
            frac = (rank - prev) / in_bucket
            return int((start + (bound - start) * frac) * 1000)
    return bounds[-1] * 1000


PROBE = r'''
import "LOG_PATH";
import "TEST_PATH";

fn show(label: &String, value: &String) -> Unit {
    println(label + "=" + value);
}
fn show_int(label: &String, value: Int) -> Unit {
    println(label + "=" + to_string(value));
}
fn show_bool(label: &String, value: Bool) -> Unit {
    if value {
        println(label + "=true");
    } else {
        println(label + "=false");
    }
}

fn main() -> Int {
    // ---- redaction table (inputs injected by the harness) ----
REDACT_PROBE
KEY_PROBE
    show(&"strict_phone", &log_scrub_strict(
        &"call +20 100 123 4567 now"));
    show(&"plain_phone", &log_scrub(
        &"call +20 100 123 4567 now"));
    show(&"pem", &log_scrub(
        &"-----BEGIN RSA PRIVATE KEY-----\nMIIabc\n-----END RSA PRIVATE KEY----- after"));

    // ---- logger behaviour ----
    var logger = Logger::buffered(&"store", LOG_WARN, 3);
    show_bool(&"filtered_info", logger.info(&"quiet"));
    show_bool(&"recorded_warn", logger.warn(&"careful"));
    show_bool(&"recorded_error", logger.error(&"boom"));
    show_int(&"count", logger.count());
    show_int(&"filtered", logger.filtered());
    show_int(&"warn_count", logger.count_level(LOG_WARN));
    logger.set_level(LOG_TRACE);
    logger.trace(&"t1");
    logger.debug(&"d1");
    logger.fatal(&"f1");
    show_int(&"count_after_evict", logger.count());
    show_int(&"dropped", logger.dropped());
    show(&"oldest_kept", &logger.line(0));

    var secure = Logger::buffered(&"auth", LOG_TRACE, 100);
    secure.add_context(&"service", &"store");
    secure.add_context(&"api_key", &"ctx-secret");
    show_bool(&"redact_value_ok",
              secure.redact_value(&"s3cr3t-value"));
    show_bool(&"redact_value_short",
              secure.redact_value(&"abc"));
    secure.info_fields(
        &"login password=hunter2 note=s3cr3t-value",
        &["user", "Password", "apiToken"],
        &["ibrahim", "hunter2", "tok123"]);
    show(&"secure_json", &secure.json(0));
    show(&"secure_logfmt", &secure.logfmt(0));
    var child = secure.child(&"auth.child");
    child.info(&"child note=s3cr3t-value");
    show(&"child_json", &child.json(0));
    show_bool(&"export_local",
              secure.export_local(&"EXPORT_PATH"));
    show_bool(&"file_sink_set",
              secure.set_file_sink(&"SINK_PATH"));
    secure.warn(&"to file token=abc123");
    show_int(&"sink_errors", secure.sink_errors());
    var bad_sink = Logger::buffered(&"x", LOG_TRACE, 10);
    bad_sink.set_file_sink(&"/nonexistent-dir-xyz/log.txt");
    bad_sink.info(&"lost sink, kept buffer");
    show_int(&"bad_sink_errors", bad_sink.sink_errors());
    show_int(&"bad_sink_count", bad_sink.count());

    // ---- metrics ----
    var metrics = Metrics::new();
    show_int(&"counter1", metrics.counter(&"requests_total", 3));
    show_int(&"counter2", metrics.counter_inc(&"requests_total"));
    show_int(&"counter_neg", metrics.counter(&"requests_total", 0 - 5));
    show_int(&"gauge1", metrics.gauge(&"queue_depth", 7));
    show_int(&"gauge2", metrics.gauge_add(&"queue_depth", 0 - 2));
    show_int(&"gauge_min",
             metrics.gauge(&"depth_min", 0 - 9223372036854775807 - 1));
    var bounds: List<Int> = [10, 50, 100, 500];
    show_bool(&"hist_buckets",
              metrics.histogram_buckets(&"latency_ms", &bounds));
    var observations: List<Int> = [5, 42, 87, 42, 900, 10, 50];
    var oi = 0;
    while oi < observations.len() {
        metrics.histogram(&"latency_ms", observations[oi]);
        oi = oi + 1;
    }
    show_int(&"hist_count", metrics.histogram_count(&"latency_ms"));
    show_int(&"hist_sum", metrics.histogram_sum(&"latency_ms"));
    show_int(&"hist_avg_milli",
             metrics.histogram_avg_milli(&"latency_ms"));
    show_int(&"hist_p50",
             metrics.histogram_quantile_milli(&"latency_ms", 500));
    show_int(&"hist_p95",
             metrics.histogram_quantile_milli(&"latency_ms", 950));
    show_int(&"hist_p0",
             metrics.histogram_quantile_milli(&"latency_ms", 0));
    metrics.counter_labels(&"http_requests_total", 1,
        &["method", "api_key"], &["POST", "label-secret"]);
    metrics.help(&"requests_total", &"Total requests token=abc");
    show(&"prometheus_begin", &"");
    print(metrics.prometheus());
    show(&"prometheus_end", &"");
    // Saturating counter: no overflow abort at the Int bound.
    var sat = Metrics::new();
    sat.counter(&"big_total", 9223372036854775807);
    show_int(&"counter_saturated", sat.counter_inc(&"big_total"));

    // ---- trace ----
    var trace = Trace::seeded(42);
    show(&"trace_id", &trace.trace_id());
    let root = trace.start_at(&"request", 1000);
    let child_span = trace.span_at(&"db.query", 1010);
    trace.set_attr(child_span, &"authorization",
                   &"Bearer abc123");
    trace.set_attr(child_span, &"table", &"orders");
    show_bool(&"end_child", trace.end_at(child_span, 1090));
    show_bool(&"end_child_twice", trace.end_at(child_span, 1091));
    show_int(&"child_duration", trace.duration_ms(child_span));
    show_bool(&"end_root", trace.end_at(root, 1120));
    show_int(&"open_count", trace.open_count());
    show(&"traceparent", &trace.traceparent(root));
    show(&"render_begin", &"");
    print(trace.render());
    show(&"render_end", &"");
    show(&"otlp", &trace.otlp_json(&"store"));
    var remote = Trace::seeded(7);
    let remote_span = remote.start_remote(&"handler",
        &"00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01");
    show_int(&"remote_span", remote_span);
    show(&"remote_trace_id", &remote.trace_id());
    show_int(&"remote_bad", remote.start_remote(&"x", &"junk"));
    var fresh1 = Trace::new();
    var fresh2 = Trace::new();
    show_bool(&"fresh_ids_differ",
              fresh1.trace_id() != fresh2.trace_id());
    show_int(&"fresh_id_len", fresh1.trace_id().len());

    // ---- diagnostics consent ----
    var diag = Diagnostics::new(false);
    show_bool(&"diag_no_consent",
              diag.capture(&"crash", &"boom password=hunter2"));
    show_int(&"diag_dropped", diag.dropped_count());
    diag.set_consent(true);
    show_bool(&"diag_consent", diag.capture(&"crash",
        &"boom password=hunter2 call +20 100 123 4567"));
    show(&"diag_report", &diag.report());
    show_bool(&"diag_remote", diag.remote_enabled());
    show_bool(&"diag_export",
              diag.export_local(&"DIAG_PATH"));

    // ---- test runner outcomes ----
    let green = suite_seeded(&"green", 5,
        |ctx: &mut TestContext| -> Unit {
            test(ctx, &"a", |c: &mut TestContext| -> Unit {
                assertTrue(c, true);
                assertFalse(c, false);
                assertEqual(c, &3, &3);
                assertEqual(c, &"x", &"x");
                assertNotEqual(c, &3, &4);
                assertNear(c, 1.0, 1.05, 0.1);
            });
            test(ctx, &"b", |c: &mut TestContext| -> Unit {
                assertThrows(c,
                    || -> Result<Int, String> {
                        return Result::Err("no");
                    });
                let nothing: Option<Int> = Option::None;
                assertNone(c, nothing);
            });
        });
    show_int(&"green_passed", green.passed);
    show_int(&"green_failed", green.failed);
    show_bool(&"green_is_green", green.is_green());
    show_int(&"green_exit", green.exit_code());

    let red = suite_seeded(&"red", 5,
        |ctx: &mut TestContext| -> Unit {
            test(ctx, &"fails", |c: &mut TestContext| -> Unit {
                assertTrue(c, false);
                assertEqualInt(c, 1, 2);
            });
            test(ctx, &"empty", |c: &mut TestContext| -> Unit {
            });
            test(ctx, &"fails", |c: &mut TestContext| -> Unit {
                assertTrue(c, true);
            });
            test_skip(ctx, &"later", &"not yet");
        });
    show_int(&"red_passed", red.passed);
    show_int(&"red_failed", red.failed);
    show_int(&"red_skipped", red.skipped);
    show_int(&"red_tests_failed", red.tests_failed);
    show_bool(&"red_is_green", red.is_green());
    show_int(&"red_exit", red.exit_code());
    show(&"red_text_begin", &"");
    println(red.text);
    show(&"red_text_end", &"");

    let empty = suite(&"empty",
        |ctx: &mut TestContext| -> Unit { });
    show_bool(&"empty_is_green", empty.is_green());
    show_int(&"empty_exit", empty.exit_code());

    // NaN never equals, tolerance included.
    let nan_suite = suite(&"nan",
        |ctx: &mut TestContext| -> Unit {
            test(ctx, &"nan", |c: &mut TestContext| -> Unit {
                let nan = 0.0 / 0.0;
                assertNear(c, nan, nan, 1.0);
            });
        });
    show_int(&"nan_failed", nan_suite.failed);

    // ---- snapshots ----
    let snap = suite_seeded(&"snap", 1,
        |ctx: &mut TestContext| -> Unit {
            ctx.snapshot_dir = "SNAP_DIR";
            test(ctx, &"snap", |c: &mut TestContext| -> Unit {
                assertSnapshot(c, &"greeting", &"hello\n");
                assertSnapshot(c, &"missing-one", &"x\n");
                assertSnapshot(c, &"../escape", &"x\n");
                assertSnapshotNear(c, &"greeting",
                                   &"hello\nworld\n", 400);
            });
        });
    show_int(&"snap_passed", snap.passed);
    show_int(&"snap_failed", snap.failed);

    // ---- property: determinism + shrink ----
    let prop_fail = suite_seeded(&"prop", 99,
        |ctx: &mut TestContext| -> Unit {
            ctx.property_cases = 50;
            propertyTestInt(ctx, &"small", 0, 100,
                |x: Int| -> Bool { return x < 10; });
        });
    show_int(&"prop_failed", prop_fail.failed);
    show(&"prop_text_begin", &"");
    println(prop_fail.text);
    show(&"prop_text_end", &"");
    let generic_prop = suite_seeded(&"gprop", 99,
        |ctx: &mut TestContext| -> Unit {
            ctx.property_cases = 30;
            propertyTest(ctx, &"even",
                |rng: &mut TestkitRng, i: Int| -> Int {
                    return testkit_rng_range(rng, 0, 50) * 2;
                },
                |v: &Int| -> Bool { return v % 2 == 0; });
        });
    show_int(&"gprop_passed", generic_prop.passed);
    show_int(&"gprop_failed", generic_prop.failed);

    // ---- fuzz: planted bug found, minimised, replayable ----
    var corpus: List<String> = ["hello", "world"];
    let fuzzed = fuzz_run(&"planted", &corpus, 500, 1234,
        |s: &String| -> Bool {
            return !test_contains(s, &"null");
        });
    show_bool(&"fuzz_passed", fuzzed.passed);
    show_int(&"fuzz_case", fuzzed.failing_case);
    show(&"fuzz_minimized", &test_escape(&fuzzed.minimized_input));
    let fuzzed2 = fuzz_run(&"planted", &corpus, 500, 1234,
        |s: &String| -> Bool {
            return !test_contains(s, &"null");
        });
    show_bool(&"fuzz_replay_same",
        fuzzed2.failing_case == fuzzed.failing_case
            && fuzzed2.minimized_input
                == fuzzed.minimized_input);
    let fuzz_ok = fuzz_run(&"clean", &corpus, 200, 7,
        |s: &String| -> Bool { return s.len() < 100000; });
    show_bool(&"fuzz_clean_passed", fuzz_ok.passed);
    show_int(&"fuzz_clean_iterations", fuzz_ok.iterations);
    var bad_corpus: List<String> = ["has XYZ inside"];
    let fuzz_bad = fuzz_run(&"bad", &bad_corpus, 10, 7,
        |s: &String| -> Bool {
            return !test_contains(s, &"XYZ");
        });
    show_bool(&"fuzz_bad_passed", fuzz_bad.passed);
    show(&"fuzz_bad_minimized",
         &test_escape(&fuzz_bad.minimized_input));

    // ---- benchmark stats (pure) + live ----
    var per_op: List<Int> = [100, 300, 200, 400, 1000, 200, 300];
    let stats = test_bench_stats(&"pure", &per_op, 1000, 500,
                                 123, 999);
    show_int(&"bench_min", stats.min_ns_per_op);
    show_int(&"bench_median", stats.median_ns_per_op);
    show_int(&"bench_mean", stats.mean_ns_per_op);
    show_int(&"bench_p95", stats.p95_ns_per_op);
    show_int(&"bench_max", stats.max_ns_per_op);
    show_int(&"bench_ops", stats.ops_per_sec);
    let live = benchmark_samples(&"live", 3,
        || -> Int { return 40 + 2; });
    show_bool(&"bench_live_median_pos",
              live.median_ns_per_op > 0);
    show_int(&"bench_live_samples", live.samples);
    show_bool(&"bench_live_checksum", live.checksum != 0);
    show(&"bench_report", &benchmark_report(&live));

    // ---- mock / fake / fixture ----
    let doubles = suite(&"doubles",
        |ctx: &mut TestContext| -> Unit {
            test(ctx, &"mock", |c: &mut TestContext| -> Unit {
                var m = mock_named::<Int>(&"clock");
                mock_expect(&mut m, 10);
                mock_expect(&mut m, 20);
                assertEqualInt(c, mock_call(&mut m, &"now"), 10);
                assertEqualInt(c, mock_call(&mut m, &"now"), 20);
                assertEqualInt(c, mock_call(&mut m, &"now"), 20);
                mock_verify(c, &m, 3);
                mock_verify_arg(c, &m, 0, &"now");
                var strict = mock::<String>();
                mock_strict(&mut strict, true);
                assertEqualString(c,
                    &mock_call(&mut strict, &"get"), &"");
                assertEqualInt(c, mock_unexpected(&strict), 1);
            });
            test(ctx, &"fake", |c: &mut TestContext| -> Unit {
                var f = fake_named::<Int>(&"store");
                fake_put(&mut f, &"a", 1);
                fake_put(&mut f, &"b", 2);
                fake_put(&mut f, &"a", 3);
                assertEqualInt(c, fake_len(&f), 2);
                match fake_get(&mut f, &"a") {
                    Some(v) => {
                        assertEqualInt(c, v, 3);
                    },
                    None => {
                        assertTrue(c, false);
                    }
                };
                assertTrue(c, fake_remove(&mut f, &"a"));
                assertFalse(c, fake_contains(&f, &"a"));
                assertEqualListString(c, &fake_keys(&f),
                                      &["b"]);
            });
        });
    show_int(&"doubles_passed", doubles.passed);
    show_int(&"doubles_failed", doubles.failed);

    var teardowns = 0;
    let fixture_suite = suite(&"fixture",
        |ctx: &mut TestContext| -> Unit {
            var fx = fixture_with_teardown(&"counter",
                || -> Int { return 41; },
                |v: &mut Int| -> Unit { });
            fixture_run(ctx, &mut fx,
                |c: &mut TestContext, v: &mut Int| -> Unit {
                    assertEqualInt(c, v, 41);
                    assertTrue(c, false);
                });
            show_int(&"fixture_setups", fx.setups);
            show_int(&"fixture_teardowns", fx.teardowns);
            var shared = fixture(&"shared",
                || -> Int { return 7; });
            fixture_run_shared(ctx, &mut shared,
                |c: &mut TestContext, v: &mut Int| -> Unit {
                    assertEqualInt(c, v, 7);
                });
            fixture_run_shared(ctx, &mut shared,
                |c: &mut TestContext, v: &mut Int| -> Unit {
                    assertEqualInt(c, v, 7);
                });
            show_int(&"shared_setups", shared.setups);
            show_bool(&"shared_close", fixture_close(&mut shared));
            show_bool(&"shared_close_twice",
                      fixture_close(&mut shared));
        });
    show_int(&"fixture_failed", fixture_suite.failed);
    return 0;
}
'''


def yev_string(s):
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') \
        .replace("\n", "\\n") + '"'


def main():
    if not YEVC.exists():
        run_ok(["cargo", "build"], cwd=ROOT, timeout=600)
    tmp = Path(tempfile.mkdtemp(prefix="yev-logtest-", dir=_check_tmp_parent()))
    try:
        redact_probe = "\n".join(
            f'    show(&"redact_{i}", &log_scrub(&{yev_string(src)}));'
            for i, (src, _want) in enumerate(REDACT_CASES))
        key_probe = "\n".join(
            f'    show_bool(&"key_{i}", log_key_sensitive('
            f'&{yev_string(k)}));'
            for i, (k, _want) in enumerate(KEY_CASES))
        snap_dir = tmp / "snapshots"
        snap_dir.mkdir()
        (snap_dir / "greeting.snap").write_text("hello\n")
        probe_src = (PROBE
                     .replace("LOG_PATH", str(ROOT / "std/log.yev"))
                     .replace("TEST_PATH", str(ROOT / "std/test.yev"))
                     .replace("REDACT_PROBE", redact_probe)
                     .replace("KEY_PROBE", key_probe)
                     .replace("EXPORT_PATH", str(tmp / "export.jsonl"))
                     .replace("SINK_PATH", str(tmp / "sink.log"))
                     .replace("DIAG_PATH", str(tmp / "diag.jsonl"))
                     .replace("SNAP_DIR", str(snap_dir)))
        probe = tmp / "probe.yev"
        probe.write_text(probe_src)
        out = run_ok([str(YEVC), "run", str(probe)],
                     timeout=300).stdout
        kv = parse_kv(out)

        # Redaction + key tables.
        for i, (src, want) in enumerate(REDACT_CASES):
            exact(f"redact[{src[:30]}]", kv.get(f"redact_{i}"), want)
        for i, (k, want) in enumerate(KEY_CASES):
            exact(f"key[{k}]", kv.get(f"key_{i}"),
                  "true" if want else "false")
        exact("strict phone", kv.get("strict_phone"),
              "call [phone] now")
        exact("plain phone kept", kv.get("plain_phone"),
              "call +20 100 123 4567 now")
        exact("pem", kv.get("pem"), "[redacted] after")

        # Logger.
        exact("filtered info", kv.get("filtered_info"), "false")
        exact("recorded warn", kv.get("recorded_warn"), "true")
        exact("count", kv.get("count"), "2")
        exact("filtered", kv.get("filtered"), "1")
        exact("evict count", kv.get("count_after_evict"), "3")
        exact("dropped", kv.get("dropped"), "2")
        check("oldest kept is trace",
              "TRACE" in kv.get("oldest_kept", ""))
        exact("redact_value ok", kv.get("redact_value_ok"), "true")
        exact("redact_value short refused",
              kv.get("redact_value_short"), "false")
        secure = json.loads(kv["secure_json"])
        exact("secure user", secure.get("user"), "ibrahim")
        exact("secure Password", secure.get("Password"), "***")
        exact("secure apiToken", secure.get("apiToken"), "***")
        exact("secure ctx api_key", secure.get("api_key"), "***")
        exact("secure service", secure.get("service"), "store")
        check("secure msg scrubbed",
              "hunter2" not in secure["msg"]
              and "s3cr3t-value" not in secure["msg"]
              and "[redacted]" in secure["msg"])
        check("logfmt no secret",
              "hunter2" not in kv["secure_logfmt"]
              and "tok123" not in kv["secure_logfmt"])
        child = json.loads(kv["child_json"])
        check("child inherits secrets",
              "s3cr3t-value" not in child["msg"])
        exact("export_local", kv.get("export_local"), "true")
        exported = (tmp / "export.jsonl").read_text()
        check("export no secret",
              "hunter2" not in exported
              and "ctx-secret" not in exported)
        sink = (tmp / "sink.log").read_text()
        check("file sink scrubbed",
              "to file" in sink and "abc123" not in sink)
        exact("sink errors", kv.get("sink_errors"), "0")
        exact("bad sink errors", kv.get("bad_sink_errors"), "1")
        exact("bad sink buffer kept", kv.get("bad_sink_count"), "1")

        # Metrics vs Python reference.
        exact("counter", kv.get("counter2"), "4")
        exact("counter negative ignored",
              kv.get("counter_neg"), "4")
        exact("gauge", kv.get("gauge2"), "5")
        exact("gauge INT_MIN", kv.get("gauge_min"),
              str(-9223372036854775808))
        observations = [5, 42, 87, 42, 900, 10, 50]
        bounds = [10, 50, 100, 500]
        counts = [0] * (len(bounds) + 1)
        for v in observations:
            for i, b in enumerate(bounds):
                if v <= b:
                    counts[i] += 1
                    break
            else:
                counts[-1] += 1
        exact("hist count", kv.get("hist_count"),
              str(len(observations)))
        exact("hist sum", kv.get("hist_sum"),
              str(sum(observations)))
        exact("hist avg milli", kv.get("hist_avg_milli"),
              str(int(sum(observations) * 1000
                      / len(observations))))
        for label, p in [("hist_p50", 500), ("hist_p95", 950),
                         ("hist_p0", 0)]:
            exact(label, kv.get(label),
                  str(prom_histogram_quantile_milli(
                      bounds, counts, p)))
        prom = out.split("prometheus_begin=\n", 1)[1] \
                  .split("prometheus_end=", 1)[0]
        check("prometheus counter",
              "requests_total 4" in prom)
        check("prometheus gauge INT_MIN",
              "depth_min -9223372036854775808" in prom)
        cumulative = 0
        for i, b in enumerate(bounds):
            cumulative += counts[i]
            check(f"prometheus bucket le={b}",
                  f'latency_ms_bucket{{le="{b}"}} {cumulative}'
                  in prom)
        check("prometheus +Inf",
              f'latency_ms_bucket{{le="+Inf"}} '
              f'{len(observations)}' in prom)
        check("prometheus label secret hidden",
              "label-secret" not in prom and "***" in prom)
        check("prometheus help scrubbed",
              "token=abc" not in prom)
        exact("counter saturated", kv.get("counter_saturated"),
              str(9223372036854775807))

        # Trace.
        check("trace id W3C shape",
              re.fullmatch(r"[0-9a-f]{32}", kv["trace_id"])
              and kv["trace_id"] != "0" * 32)
        exact("end child", kv.get("end_child"), "true")
        exact("end twice false", kv.get("end_child_twice"),
              "false")
        exact("child duration", kv.get("child_duration"), "80")
        exact("open count", kv.get("open_count"), "0")
        check("traceparent shape",
              re.fullmatch(
                  r"00-[0-9a-f]{32}-[0-9a-f]{16}-01",
                  kv["traceparent"]))
        render = out.split("render_begin=\n", 1)[1] \
                    .split("render_end=", 1)[0]
        exact("render", render,
              "request (120ms)\n  db.query (80ms)\n")
        otlp = json.loads(kv["otlp"])
        spans = otlp["resourceSpans"][0]["scopeSpans"][0]["spans"]
        exact("otlp span count", str(len(spans)), "2")
        attrs = {a["key"]: a["value"]["stringValue"]
                 for a in spans[1]["attributes"]}
        exact("otlp auth redacted", attrs.get("authorization"),
              "***")
        exact("otlp table kept", attrs.get("table"), "orders")
        exact("remote trace id", kv.get("remote_trace_id"),
              "4bf92f3577b34da6a3ce929d0e0e4736")
        exact("remote bad header", kv.get("remote_bad"), "-1")
        exact("fresh ids differ", kv.get("fresh_ids_differ"),
              "true")
        exact("fresh id len", kv.get("fresh_id_len"), "32")

        # Diagnostics.
        exact("diag no consent", kv.get("diag_no_consent"),
              "false")
        exact("diag dropped", kv.get("diag_dropped"), "1")
        exact("diag consent", kv.get("diag_consent"), "true")
        diag = json.loads(kv["diag_report"])
        check("diag scrubbed strict",
              "hunter2" not in diag["msg"]
              and "100 123" not in diag["msg"]
              and "[phone]" in diag["msg"])
        exact("diag remote off", kv.get("diag_remote"), "false")
        exact("diag export", kv.get("diag_export"), "true")
        check("diag export file scrubbed",
              "hunter2" not in (tmp / "diag.jsonl").read_text())

        # Test runner.
        exact("green passed", kv.get("green_passed"), "8")
        exact("green failed", kv.get("green_failed"), "0")
        exact("green is_green", kv.get("green_is_green"), "true")
        exact("green exit", kv.get("green_exit"), "0")
        exact("red failed assertions", kv.get("red_failed"), "4")
        exact("red skipped", kv.get("red_skipped"), "1")
        exact("red tests failed", kv.get("red_tests_failed"), "3")
        exact("red is_green", kv.get("red_is_green"), "false")
        exact("red exit", kv.get("red_exit"), "1")
        red_text = out.split("red_text_begin=\n", 1)[1] \
                      .split("red_text_end=", 1)[0]
        check("red names empty test",
              "no assertions ran" in red_text)
        check("red names duplicate",
              "duplicate test name" in red_text)
        exact("empty not green", kv.get("empty_is_green"),
              "false")
        exact("empty exit", kv.get("empty_exit"), "1")
        exact("nan fails", kv.get("nan_failed"), "1")

        # Snapshots: greeting exact + near pass; missing and
        # traversal fail.
        exact("snap passed", kv.get("snap_passed"), "2")
        exact("snap failed", kv.get("snap_failed"), "2")
        check("no snapshot escape",
              not (tmp / "escape.snap").exists())

        # Property: shrink to the brute-force minimum (10).
        exact("prop failed", kv.get("prop_failed"), "1")
        prop_text = out.split("prop_text_begin=\n", 1)[1] \
                       .split("prop_text_end=", 1)[0]
        check("prop counterexample shrunk to 10",
              "counterexample=10" in prop_text
              or "counterexample: 10" in prop_text
              or "=10" in prop_text)
        check("prop seed reported", "seed" in prop_text)
        exact("generic prop passed", kv.get("gprop_passed"), "1")
        exact("generic prop failed", kv.get("gprop_failed"), "0")

        # Fuzz.
        exact("fuzz found bug", kv.get("fuzz_passed"), "false")
        check("fuzz minimized contains null",
              "null" in kv.get("fuzz_minimized", ""))
        check("fuzz minimized short",
              len(kv.get("fuzz_minimized", "")) <= 8)
        exact("fuzz replay deterministic",
              kv.get("fuzz_replay_same"), "true")
        exact("fuzz clean", kv.get("fuzz_clean_passed"), "true")
        exact("fuzz clean iterations",
              kv.get("fuzz_clean_iterations"), "200")
        exact("fuzz bad corpus", kv.get("fuzz_bad_passed"),
              "false")
        exact("fuzz bad minimized", kv.get("fuzz_bad_minimized"),
              "XYZ")

        # Benchmark stats vs statistics module.
        per_op = [100, 300, 200, 400, 1000, 200, 300]
        exact("bench min", kv.get("bench_min"), str(min(per_op)))
        exact("bench median", kv.get("bench_median"),
              str(int(statistics.median(per_op))))
        exact("bench mean", kv.get("bench_mean"),
              str(int(statistics.mean(per_op))))
        exact("bench max", kv.get("bench_max"), str(max(per_op)))
        exact("bench ops", kv.get("bench_ops"),
              str(1000000000 // int(statistics.median(per_op))))
        exact("bench live median", kv.get("bench_live_median_pos"),
              "true")
        exact("bench live samples", kv.get("bench_live_samples"),
              "3")
        check("bench report method",
              "clock=monotonic_ms" in kv.get("bench_report", "")
              and "samples=3" in kv.get("bench_report", ""))

        # Doubles + fixture.
        exact("doubles failed", kv.get("doubles_failed"), "0")
        check("doubles passed > 0",
              int(kv.get("doubles_passed", "0")) >= 10)
        exact("fixture setups", kv.get("fixture_setups"), "1")
        exact("fixture teardown on failure",
              kv.get("fixture_teardowns"), "1")
        exact("shared setups once", kv.get("shared_setups"), "1")
        exact("shared close", kv.get("shared_close"), "true")
        exact("shared close twice",
              kv.get("shared_close_twice"), "false")
        exact("fixture suite failed count",
              kv.get("fixture_failed"), "1")

        # Snapshot update mode creates, then passes clean.
        upd_dir = tmp / "upd"
        upd_dir.mkdir()
        upd_probe = tmp / "upd.yev"
        upd_probe.write_text(f'''
import "{ROOT}/std/test.yev";
fn main() -> Int {{
    let report = suite(&"upd", |ctx: &mut TestContext| -> Unit {{
        ctx.snapshot_dir = "{upd_dir}";
        test(ctx, &"s", |c: &mut TestContext| -> Unit {{
            assertSnapshot(c, &"made", &"fresh\\n");
        }});
    }});
    println(report.text);
    return report.exit_code();
}}
''')
        r = run([str(YEVC), "run", str(upd_probe)])
        check("snapshot missing fails without update",
              r.returncode == 1)
        r = run([str(YEVC), "run", str(upd_probe)],
                env={"YEV_UPDATE_SNAPSHOTS": "1"})
        check("snapshot update creates",
              r.returncode == 0
              and (upd_dir / "made.snap").read_text() == "fresh\n")
        r = run([str(YEVC), "run", str(upd_probe)])
        check("snapshot passes after create", r.returncode == 0)

        # Filter env: only matching tests run.
        filt = tmp / "filter.yev"
        filt.write_text(f'''
import "{ROOT}/std/test.yev";
fn main() -> Int {{
    let report = suite(&"f", |ctx: &mut TestContext| -> Unit {{
        test(ctx, &"alpha", |c: &mut TestContext| -> Unit {{
            assertTrue(c, true);
        }});
        test(ctx, &"beta", |c: &mut TestContext| -> Unit {{
            assertTrue(c, false);
        }});
    }});
    println("run=" + to_string(report.tests_run)
        + " skipped=" + to_string(report.tests_skipped));
    return report.exit_code();
}}
''')
        r = run_ok([str(YEVC), "run", str(filt)],
                   env={"YEV_TEST_FILTER": "alpha"})
        check("filter runs one", "run=1 skipped=1" in r.stdout)

        # Outside-developer trial: the example, as shipped.
        r = run_ok([str(YEVC), "run",
                    str(ROOT / "examples/log_test_catalog.yev")],
                   cwd=ROOT, timeout=300)
        check("example green", "RESULT: PASS" in r.stdout)
        check("example redacts", "live-token-123" not in r.stdout
              and "hunter2" not in r.stdout)
        check("example arabic summary", "تمر سكري" in r.stdout)

        # yevc test runner: golden files + timeout surface,
        # and a panic-expectation file (exit 101 + stderr).
        proj = tmp / "proj"
        (proj / "tests").mkdir(parents=True)
        (proj / "tests" / "ok.yev").write_text(
            'fn main() -> Int { println("ok"); return 0; }\n')
        (proj / "tests" / "ok.expected").write_text("ok\n")
        r = run_ok([str(YEVC), "test", str(proj)])
        check("yevc test passes", "1/1 tests passed" in r.stdout)
        panic_src = tmp / "panic.yev"
        panic_src.write_text(
            'fn main() -> Int { panic(&"expected boom"); }\n')
        panic_bin = tmp / "panic-bin"
        run_ok([str(YEVC), "build", str(panic_src),
                "-o", str(panic_bin)])
        r = run([str(panic_bin)])
        check("panic exit 101", r.returncode == 101)
        check("panic stderr", "expected boom" in r.stderr)

        # libc-linker rerun of the probe subset (example).
        cc_bin = tmp / "example-cc"
        run_ok([str(YEVC), "build",
                str(ROOT / "examples/log_test_catalog.yev"),
                "-o", str(cc_bin), "--linker=cc"], timeout=300)
        r = run_ok([str(cc_bin)], cwd=ROOT, timeout=300)
        check("libc example green", "RESULT: PASS" in r.stdout)

        # AArch64 emission + assembly (execution is device
        # proof, deferred like every other closure).
        if shutil.which("clang"):
            asm = run_ok([str(YEVC), "emit-asm-aarch64",
                          str(ROOT
                              / "examples/log_test_catalog.yev")],
                         timeout=300).stdout
            asm_path = tmp / "example.s"
            asm_path.write_text(asm)
            run_ok(["clang", "--target=aarch64-linux-gnu",
                    "-c", str(asm_path),
                    "-o", str(tmp / "example.o")], timeout=300)
            check("aarch64 assembles", True)
        else:
            print("note: clang absent, AArch64 assembly skipped")

        print(f"check_closure_logtest: PASS "
              f"({REF_COUNT[0]} REF comparisons, "
              f"{CHECK_COUNT[0]} checks)")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
